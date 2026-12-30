---------------------------- MODULE ShopPayments ----------------------------
(* Bank transfers settling Nana Shop invoices while AI replies spend the same account balance.

   Code: web/backend/app/shop/billing.py  _process, _settle
         web/backend/app/shop/usage.py    locked_billing, add_prepaid_credit, consume

   One step here is one step PostgreSQL makes indivisible: taking a row lock, a read, or a commit. Uncommitted
   writes are not visible, so they appear at the commit. The server may stop between any two steps, which drops
   the open transaction and its locks. The bank feed sends a transfer again until it gets an answer.

   Not covered: a manual confirm by an admin, invoices of different accounts, and the weekly reset. *)
EXTENDS Naturals, FiniteSets

CONSTANTS Transfers,    \* bank transactions
          Replies,      \* AI replies that each spend 1
          Invoices,
          MaxCrashes,
          OneCommit,    \* TRUE: ledger row and activation share a commit. FALSE: the code before 2026-12-30
          LockBalance   \* TRUE: the balance is read under a row lock. FALSE: the code before 2026-12-30

CONSTANT InvoiceOf      \* [Transfers -> Invoices], several transfers may name one invoice

VARIABLES ledger,       \* committed shop_payment_events.result, or "none"
          settledBy,    \* the transfer that paid each invoice, or "none"
          balance, spent,
          invoiceLock, balanceLock,
          step, seen,   \* where each worker is, and the balance it read
          answered, crashes

vars == <<ledger, settledBy, balance, spent, invoiceLock, balanceLock, step, seen, answered, crashes>>
Workers == Transfers \cup Replies
Start == Cardinality(Replies)

Init == /\ ledger = [t \in Transfers |-> "none"]
        /\ settledBy = [i \in Invoices |-> "none"]
        /\ balance = Start /\ spent = {}
        /\ invoiceLock = [i \in Invoices |-> "free"]
        /\ balanceLock = "free"
        /\ step = [w \in Workers |-> "start"]
        /\ seen = [w \in Workers |-> 0]
        /\ answered = {} /\ crashes = 0

Free(w) == /\ invoiceLock' = [i \in Invoices |-> IF invoiceLock[i] = w THEN "free" ELSE invoiceLock[i]]
           /\ balanceLock' = IF balanceLock = w THEN "free" ELSE balanceLock

(* The unique (provider, txn_id) row: a transfer already recorded is answered as a duplicate. *)
Receive(t) ==
  /\ step[t] = "start" /\ t \notin answered
  /\ IF ledger[t] # "none"
       THEN answered' = answered \cup {t} /\ UNCHANGED <<ledger, step>>
       ELSE IF OneCommit
         THEN step' = [step EXCEPT ![t] = "flip"] /\ UNCHANGED <<ledger, answered>>
         ELSE /\ ledger' = [ledger EXCEPT ![t] =
                    IF settledBy[InvoiceOf[t]] = "none" THEN "confirmed" ELSE "already_paid"]
              /\ IF settledBy[InvoiceOf[t]] = "none"
                   THEN step' = [step EXCEPT ![t] = "flip"] /\ UNCHANGED answered
                   ELSE answered' = answered \cup {t} /\ UNCHANGED step
  /\ UNCHANGED <<settledBy, balance, spent, invoiceLock, balanceLock, seen, crashes>>

(* UPDATE shop_invoices SET status='paid' WHERE status<>'paid' *)
Flip(t) ==
  LET i == InvoiceOf[t] IN
  /\ step[t] = "flip" /\ invoiceLock[i] = "free"
  /\ IF settledBy[i] = "none"
       THEN /\ invoiceLock' = [invoiceLock EXCEPT ![i] = t]
            /\ step' = [step EXCEPT ![t] = "read"]
            /\ UNCHANGED <<ledger, answered>>
       ELSE /\ ledger' = IF OneCommit THEN [ledger EXCEPT ![t] = "already_paid"] ELSE ledger
            /\ answered' = answered \cup {t}
            /\ step' = [step EXCEPT ![t] = "start"]
            /\ UNCHANGED invoiceLock
  /\ UNCHANGED <<settledBy, balance, spent, balanceLock, seen, crashes>>

ReadBalance(w) ==
  /\ \/ w \in Transfers /\ step[w] = "read"
     \/ w \in Replies /\ step[w] = "start" /\ w \notin spent
  /\ LockBalance => balanceLock = "free"
  /\ balanceLock' = IF LockBalance THEN w ELSE balanceLock
  /\ seen' = [seen EXCEPT ![w] = balance]
  /\ step' = [step EXCEPT ![w] = "commit"]
  /\ UNCHANGED <<ledger, settledBy, balance, spent, invoiceLock, answered, crashes>>

CommitPayment(t) ==
  /\ t \in Transfers /\ step[t] = "commit"
  /\ balance' = seen[t] + 1
  /\ settledBy' = [settledBy EXCEPT ![InvoiceOf[t]] = t]
  /\ ledger' = [ledger EXCEPT ![t] = "confirmed"]
  /\ answered' = answered \cup {t}
  /\ step' = [step EXCEPT ![t] = "start"]
  /\ Free(t) /\ UNCHANGED <<spent, seen, crashes>>

CommitReply(r) ==
  /\ r \in Replies /\ step[r] = "commit"
  /\ balance' = seen[r] - 1
  /\ spent' = spent \cup {r}
  /\ step' = [step EXCEPT ![r] = "start"]
  /\ Free(r) /\ UNCHANGED <<ledger, settledBy, seen, answered, crashes>>

Crash(w) ==
  /\ crashes < MaxCrashes /\ step[w] # "start"
  /\ crashes' = crashes + 1
  /\ step' = [step EXCEPT ![w] = "start"]
  /\ Free(w) /\ UNCHANGED <<ledger, settledBy, balance, spent, seen, answered>>

Finished == answered = Transfers /\ spent = Replies

Next == \/ \E t \in Transfers : Receive(t) \/ Flip(t) \/ CommitPayment(t)
        \/ \E r \in Replies : CommitReply(r)
        \/ \E w \in Workers : ReadBalance(w) \/ Crash(w)
        \/ Finished /\ UNCHANGED vars   \* any other state with no next step is a deadlock

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
(* Once the bank has its answer, the transfer bought something or a person will look at it. *)
NoPaymentIsLost ==
  \A t \in answered : settledBy[InvoiceOf[t]] = t \/ ledger[t] = "already_paid"

(* Every settled invoice and every reply changed the balance exactly once. *)
BalanceIsRight ==
  balance = Start + Cardinality({i \in Invoices : settledBy[i] # "none"}) - Cardinality(spent)
=============================================================================
