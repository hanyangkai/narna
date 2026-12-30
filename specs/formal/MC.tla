---- MODULE MC ----
EXTENDS ShopPayments
\* t1 and t2 pay the same invoice (a customer who transfers twice), t3 pays another.
Pays == [t \in {"t1", "t2", "t3"} |-> IF t = "t3" THEN "i2" ELSE "i1"]
====
