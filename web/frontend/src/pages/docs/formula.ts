/** The spreadsheet calculator: reads what was typed, computes formulas, and moves references when cells move. */

export type Cell = { v?: string; f?: string; a?: string; bg?: string; b?: 1; i?: 1 };
export type SheetData = { name: string; rows: number; cols: number; cells: Record<string, Cell>; widths: Record<string, number>; tick: number };
export type Fail = { error: string };
export type Value = number | string | boolean | null | Fail;
type Arg = Value | Value[][];

export const isFail = (value: unknown): value is Fail => typeof value === "object" && value !== null && "error" in value;
const fail = (error: string): Fail => ({ error });

export function columnName(index: number): string {
  let name = "";
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) name = String.fromCharCode(65 + ((n - 1) % 26)) + name;
  return name;
}

export const address = (row: number, col: number) => `${columnName(col)}${row + 1}`;

export function readAddress(text: string): [number, number] | null {
  const match = /^\$?([A-Z]{1,3})\$?(\d+)$/i.exec(text);
  if (!match) return null;
  let col = 0;
  for (const letter of match[1].toUpperCase()) col = col * 26 + letter.charCodeAt(0) - 64;
  return Number(match[2]) > 0 ? [Number(match[2]) - 1, col - 1] : null;
}

// ------------------------------------------------------------------ typed values

const DAY = 86_400_000;
const EPOCH = Date.UTC(1899, 11, 30);
export const dateNumber = (year: number, month: number, day: number) => Math.round((Date.UTC(year, month - 1, day) - EPOCH) / DAY);
const numberDate = (value: number) => new Date(EPOCH + Math.floor(value) * DAY);

export type Typed = { value: Value; format?: "vnd" | "percent" | "date" | "number" };

/** 1.200.000, 1,200,000, 12,5, 10%, 50.000đ and 25/12/2026 are numbers. A code such as 0901 stays text. */
export function readTyped(raw: string): Typed {
  const text = raw.trim().replace(/\u00a0/g, "");
  if (!text) return { value: raw ? raw : null };
  const date = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text);
  if (date) {
    const [day, month, year] = [Number(date[1]), Number(date[2]), Number(date[3])];
    const check = new Date(Date.UTC(year, month - 1, day));
    if (check.getUTCMonth() === month - 1 && check.getUTCDate() === day) return { value: dateNumber(year, month, day), format: "date" };
    return { value: raw };
  }
  if (/^(true|false)$/i.test(text)) return { value: text.toLowerCase() === "true" };
  const percent = /^(-?\d+(?:[.,]\d+)?)\s*%$/.exec(text);
  if (percent) return { value: Number(percent[1].replace(",", ".")) / 100, format: "percent" };
  const money = /\s*(đ|₫|vnd|vnđ)$/i.test(text);
  const bare = text.replace(/\s*(đ|₫|vnd|vnđ)$/i, "");
  if (!/^-?\d[\d.,]*$/.test(bare) || /^0\d+$/.test(bare)) return { value: raw };
  if (/^-?\d{1,3}([.,]\d{3})+$/.test(bare)) return { value: Number(bare.replace(/[.,]/g, "")), format: money ? "vnd" : "number" };
  if (/^-?\d+([.,]\d+)?$/.test(bare)) return { value: Number(bare.replace(",", ".")), format: money ? "vnd" : undefined };
  return { value: raw };
}

export function show(value: Value, format: string | undefined, lang: "vi" | "en"): string {
  if (value === null) return "";
  if (isFail(value)) return value.error;
  if (typeof value === "boolean") return value ? "TRUE" : "FALSE";
  if (typeof value === "string") return value;
  const locale = lang === "vi" ? "vi-VN" : "en-US";
  const digits = (most: number, least = 0) => value.toLocaleString(locale, { maximumFractionDigits: most, minimumFractionDigits: least });
  if (format === "date") {
    const day = numberDate(value);
    return `${String(day.getUTCDate()).padStart(2, "0")}/${String(day.getUTCMonth() + 1).padStart(2, "0")}/${day.getUTCFullYear()}`;
  }
  if (format === "vnd") return `${digits(0)} ₫`;
  if (format === "usd") return `$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  if (format === "percent") return `${(value * 100).toLocaleString(locale, { maximumFractionDigits: 1 })}%`;
  if (format === "number") return digits(2);
  return String(Number(value.toPrecision(12))).replace(".", lang === "vi" ? "," : ".");
}

// ------------------------------------------------------------------ reading a formula

type Token = { kind: "num" | "str" | "cols" | "ref" | "name" | "op"; text: string; start: number };
const SHEET = "(?:'(?:[^']|'')+'|[\\p{L}_][\\p{L}\\p{N}_.]*)!";
const TOKEN = new RegExp(`\\s*(?:(\\d+(?:\\.\\d+)?(?:[eE][+-]?\\d+)?|\\.\\d+)|("(?:[^"]|"")*")|((?:${SHEET})?\\$?[A-Za-z]{1,3}:\\$?[A-Za-z]{1,3}(?![\\p{L}\\p{N}_(.]))|((?:${SHEET})?\\$?[A-Za-z]{1,3}\\$?\\d+(?![\\p{L}\\p{N}_(.]))|([\\p{L}_][\\p{L}\\p{N}_.]*)|(<>|<=|>=|[-+*/^&=<>%(),;:]))`, "uy");

function tokens(source: string): Token[] {
  const out: Token[] = [];
  TOKEN.lastIndex = 0;
  let at = 0;
  while (at < source.trimEnd().length) {
    TOKEN.lastIndex = at;
    const match = TOKEN.exec(source);
    if (!match) throw fail("#ERROR!");
    const index = [1, 2, 3, 4, 5, 6].find((group) => match[group] !== undefined) as number;
    const text = match[index];
    out.push({ kind: (["num", "str", "cols", "ref", "name", "op"] as const)[index - 1], text, start: TOKEN.lastIndex - text.length });
    at = TOKEN.lastIndex;
  }
  return out;
}

type Ref = { sheet: string | null; row: number; col: number };
type Node =
  | { t: "val"; value: Value }
  | { t: "ref"; ref: Ref }
  | { t: "range"; from: Ref; to: Ref }
  | { t: "call"; name: string; args: Node[] }
  | { t: "bin"; op: string; left: Node; right: Node }
  | { t: "neg" | "pct"; node: Node };

function readRef(text: string): Ref {
  const bang = text.lastIndexOf("!");
  const place = readAddress(text.slice(bang + 1)) as [number, number];
  const sheet = bang < 0 ? null : text.slice(0, bang).replace(/^'|'$/g, "").replace(/''/g, "'");
  return { sheet, row: place[0], col: place[1] };
}

const LEVEL: Record<string, number> = { "=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5 };

function parse(source: string): Node {
  const list = tokens(source);
  let at = 0;
  const peek = () => list[at]?.text;
  const take = (text: string) => {
    if (peek() !== text) throw fail("#ERROR!");
    at += 1;
  };
  const primary = (): Node => {
    const token = list[at++];
    if (!token) throw fail("#ERROR!");
    if (token.kind === "num") return { t: "val", value: Number(token.text) };
    if (token.kind === "str") return { t: "val", value: token.text.slice(1, -1).replace(/""/g, '"') };
    if (token.kind === "cols") {
      const [first, last] = token.text.split(":");
      return { t: "range", from: readRef(`${first}1`), to: readRef(`${last}99999`) };
    }
    if (token.kind === "ref") {
      const from = readRef(token.text);
      if (peek() !== ":") return { t: "ref", ref: from };
      at += 1;
      const end = list[at++];
      if (end?.kind !== "ref") throw fail("#ERROR!");
      return { t: "range", from, to: readRef(end.text) };
    }
    if (token.kind === "name") {
      const name = token.text.toUpperCase();
      if (peek() !== "(") {
        if (name === "TRUE" || name === "FALSE") return { t: "val", value: name === "TRUE" };
        throw fail("#NAME?");
      }
      at += 1;
      const args: Node[] = [];
      while (peek() !== ")") {
        if (peek() === "," || peek() === ";") {
          args.push({ t: "val", value: null });
          at += 1;
          continue;
        }
        args.push(binary(1));
        if (peek() === "," || peek() === ";") {
          at += 1;
          if (peek() === ")") args.push({ t: "val", value: null });
        } else if (peek() !== ")") throw fail("#ERROR!");
      }
      take(")");
      return { t: "call", name, args };
    }
    if (token.text === "(") {
      const inner = binary(1);
      take(")");
      return inner;
    }
    if (token.text === "-") return { t: "neg", node: unary() };
    if (token.text === "+") return unary();
    throw fail("#ERROR!");
  };
  const unary = (): Node => {
    let node = primary();
    while (peek() === "%") {
      at += 1;
      node = { t: "pct", node };
    }
    return node;
  };
  const binary = (level: number): Node => {
    let left = unary();
    for (;;) {
      const op = peek();
      const own = list[at]?.kind === "op" ? LEVEL[op] : undefined;
      if (!own || own < level) return left;
      at += 1;
      left = { t: "bin", op, left, right: binary(own + 1) };
    }
  };
  const node = binary(1);
  if (at < list.length) throw fail("#ERROR!");
  return node;
}

const PARSED = new Map<string, Node | Fail>();
function parsed(formula: string): Node | Fail {
  let node = PARSED.get(formula);
  if (!node) {
    try {
      node = parse(formula.slice(1));
    } catch (error) {
      node = isFail(error) ? error : fail("#ERROR!");
    }
    if (PARSED.size > 5000) PARSED.clear();
    PARSED.set(formula, node);
  }
  return node;
}

// ------------------------------------------------------------------ functions

const single = (arg: Arg | undefined): Value => {
  const value = Array.isArray(arg) ? (arg[0]?.[0] ?? null) : (arg ?? null);
  if (isFail(value)) throw value;
  return value;
};
const toNumber = (value: Value): number => {
  if (isFail(value)) throw value;
  if (value === null || value === "") return 0;
  if (typeof value === "number") return value;
  if (typeof value === "boolean") return value ? 1 : 0;
  const typed = readTyped(value).value;
  if (typeof typed === "number") return typed;
  throw fail("#VALUE!");
};
const num = (arg: Arg | undefined, missing?: number): number => (arg === undefined && missing !== undefined ? missing : toNumber(single(arg)));
const str = (arg: Arg | undefined): string => {
  const value = single(arg);
  return value === null ? "" : typeof value === "boolean" ? (value ? "TRUE" : "FALSE") : String(value);
};
const truth = (value: Value): boolean => {
  if (isFail(value)) throw value;
  if (typeof value === "string") {
    if (/^(true|false)$/i.test(value)) return value.toLowerCase() === "true";
    throw fail("#VALUE!");
  }
  return Boolean(value);
};
const flat = (args: Arg[]): Value[] => args.flatMap((arg) => (Array.isArray(arg) ? arg.flat() : [arg]));
/** In a range only numbers count. A value written into the call counts as a number, or is an error. */
const numbers = (args: Arg[]): number[] =>
  args.flatMap((arg) => {
    if (!Array.isArray(arg)) return arg === null ? [] : [toNumber(arg)];
    return arg.flat().flatMap((value) => {
      if (isFail(value)) throw value;
      return typeof value === "number" ? [value] : [];
    });
  });
const grid = (arg: Arg | undefined): Value[][] => (Array.isArray(arg) ? arg : [[arg ?? null]]);
const edge = (value: number) => (Number.isFinite(value) ? value : 0);
const total = (list: number[]) => list.reduce((sum, value) => sum + value, 0);
const fix = (value: number) => (Number.isFinite(value) ? value : fail("#NUM!"));

function round(value: number, digits: number, how: (n: number) => number): number {
  const shift = (n: number, by: number) => {
    const [base, power = "0"] = String(n).split("e");
    return Number(`${base}e${Number(power) + by}`);
  };
  return Math.sign(value) * shift(how(shift(Math.abs(value), digits)), -digits);
}

function compare(left: Value, right: Value): number {
  const rank = (value: Value) => (value === null ? -1 : typeof value === "number" ? 0 : typeof value === "string" ? 1 : 2);
  if (left === null) left = typeof right === "string" ? "" : typeof right === "boolean" ? false : 0;
  if (right === null) right = typeof left === "string" ? "" : typeof left === "boolean" ? false : 0;
  if (rank(left) !== rank(right)) return rank(left) - rank(right);
  if (typeof left === "string") {
    const [a, b] = [left.toLowerCase(), (right as string).toLowerCase()];
    return a === b ? 0 : a < b ? -1 : 1;
  }
  return Number(left) - Number(right);
}

/** A condition such as ">=10", "Áo*" or a plain value. */
function matcher(arg: Arg | undefined): (value: Value) => boolean {
  const rule = single(arg);
  const match = typeof rule === "string" ? /^(<>|<=|>=|=|<|>)(.*)$/s.exec(rule) : null;
  const op = match?.[1] || "=";
  const wanted = match ? readTyped(match[2]).value : typeof rule === "string" ? readTyped(rule).value : rule;
  if (op === "=" || op === "<>") {
    let same: (value: Value) => boolean;
    if (typeof wanted === "string") {
      const source = wanted.toLowerCase().replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".");
      const pattern = new RegExp(`^${source}$`, "s");
      same = (value) => typeof value === "string" && pattern.test(value.toLowerCase());
    } else same = (value) => (wanted === null ? value === null || value === "" : value !== null && !isFail(value) && (typeof value === "string" ? readTyped(value).value : value) === wanted);
    return op === "=" ? same : (value) => !same(value);
  }
  return (value) => {
    if (value === null || isFail(value) || typeof value !== typeof wanted) return false;
    const order = compare(value, wanted);
    return op === "<" ? order < 0 : op === ">" ? order > 0 : op === "<=" ? order <= 0 : order >= 0;
  };
}

/** Rows of the first range where every (range, condition) pair fits. */
function chosen(pairs: Arg[]): (index: number) => boolean {
  const tests: Array<[Value[], (value: Value) => boolean]> = [];
  for (let at = 0; at < pairs.length; at += 2) tests.push([grid(pairs[at]).flat(), matcher(pairs[at + 1])]);
  return (index) => tests.every(([list, fits]) => fits(list[index] ?? null));
}

function find(list: Value[], wanted: Value, near: number): number {
  if (near === 0) return list.findIndex((value) => value !== null && !isFail(value) && compare(value, wanted) === 0);
  let best = -1;
  for (let index = 0; index < list.length; index += 1) {
    const value = list[index];
    if (value === null || isFail(value) || typeof value !== typeof wanted) continue;
    const order = compare(value, wanted) * near;
    if (order <= 0) best = index;
    else break;
  }
  return best;
}

const picked = (args: Arg[], start: number, values: Value[]) => {
  const fits = chosen(args.slice(start));
  return values.filter((value, index): value is number => typeof value === "number" && fits(index));
};
const average = (list: number[]) => (list.length ? total(list) / list.length : fail("#DIV/0!"));
const need = (index: number) => {
  if (index < 0) throw fail("#N/A");
  return index;
};
const sorted = (args: Arg[]) => numbers(args).sort((a, b) => a - b);

const FUNCTIONS: Record<string, (args: Arg[]) => Arg> = {
  SUM: (a) => total(numbers(a)),
  AVERAGE: (a) => average(numbers(a)),
  MIN: (a) => edge(numbers(a).reduce((low, value) => Math.min(low, value), Infinity)),
  MAX: (a) => edge(numbers(a).reduce((high, value) => Math.max(high, value), -Infinity)),
  COUNT: (a) => flat(a).filter((value) => typeof value === "number").length,
  COUNTA: (a) => flat(a).filter((value) => value !== null).length,
  COUNTBLANK: (a) => flat(a).filter((value) => value === null || value === "").length,
  MEDIAN: (a) => {
    const list = sorted(a);
    const middle = Math.floor(list.length / 2);
    return !list.length ? fail("#NUM!") : list.length % 2 ? list[middle] : (list[middle - 1] + list[middle]) / 2;
  },
  STDEV: (a) => {
    const list = numbers(a);
    const mean = total(list) / list.length;
    return list.length < 2 ? fail("#DIV/0!") : Math.sqrt(total(list.map((value) => (value - mean) ** 2)) / (list.length - 1));
  },
  PRODUCT: (a) => numbers(a).reduce((all, value) => all * value, 1),
  LARGE: (a) => sorted([a[0]]).reverse()[num(a[1]) - 1] ?? fail("#NUM!"),
  SMALL: (a) => sorted([a[0]])[num(a[1]) - 1] ?? fail("#NUM!"),
  RANK: (a) => {
    const [value, list, up] = [num(a[0]), numbers([a[1]]), num(a[2], 0)];
    return list.includes(value) ? list.filter((other) => (up ? other < value : other > value)).length + 1 : fail("#N/A");
  },
  SUMPRODUCT: (a) => {
    const lists = a.map((arg) => grid(arg).flat());
    if (lists.some((list) => list.length !== lists[0].length)) return fail("#VALUE!");
    return total(lists[0].map((_, index) => lists.reduce((all, list) => all * (typeof list[index] === "number" ? (list[index] as number) : isFail(list[index]) ? toNumber(list[index]) : 0), 1)));
  },
  COUNTIF: (a) => grid(a[0]).flat().filter(matcher(a[1])).length,
  COUNTIFS: (a) => {
    const fits = chosen(a);
    return grid(a[0]).flat().filter((_, index) => fits(index)).length;
  },
  SUMIF: (a) => total(picked([a[0], a[1]], 0, grid(a[2] ?? a[0]).flat())),
  SUMIFS: (a) => total(picked(a, 1, grid(a[0]).flat())),
  AVERAGEIF: (a) => average(picked([a[0], a[1]], 0, grid(a[2] ?? a[0]).flat())),
  AVERAGEIFS: (a) => average(picked(a, 1, grid(a[0]).flat())),
  MINIFS: (a) => edge(Math.min(...picked(a, 1, grid(a[0]).flat()))),
  MAXIFS: (a) => edge(Math.max(...picked(a, 1, grid(a[0]).flat()))),
  AND: (a) => flat(a).filter((value) => value !== null).every(truth),
  OR: (a) => flat(a).filter((value) => value !== null).some(truth),
  NOT: (a) => !truth(single(a[0])),
  ROUND: (a) => round(num(a[0]), num(a[1], 0), Math.round),
  ROUNDUP: (a) => round(num(a[0]), num(a[1], 0), Math.ceil),
  ROUNDDOWN: (a) => round(num(a[0]), num(a[1], 0), Math.floor),
  INT: (a) => Math.floor(num(a[0])),
  TRUNC: (a) => round(num(a[0]), num(a[1], 0), Math.floor),
  ABS: (a) => Math.abs(num(a[0])),
  MOD: (a) => {
    const [value, by] = [num(a[0]), num(a[1])];
    return by ? value - by * Math.floor(value / by) : fail("#DIV/0!");
  },
  POWER: (a) => fix(num(a[0]) ** num(a[1])),
  SQRT: (a) => fix(Math.sqrt(num(a[0]))),
  CEILING: (a) => Math.ceil(num(a[0]) / num(a[1], 1)) * num(a[1], 1),
  FLOOR: (a) => Math.floor(num(a[0]) / num(a[1], 1)) * num(a[1], 1),
  VLOOKUP: (a) => {
    const table = grid(a[1]);
    const row = need(find(table.map((line) => line[0]), single(a[0]), a[3] === undefined || truth(single(a[3])) ? 1 : 0));
    return table[row][num(a[2]) - 1] === undefined ? fail("#REF!") : table[row][num(a[2]) - 1];
  },
  HLOOKUP: (a) => {
    const table = grid(a[1]);
    const col = need(find(table[0], single(a[0]), a[3] === undefined || truth(single(a[3])) ? 1 : 0));
    return table[num(a[2]) - 1] === undefined ? fail("#REF!") : table[num(a[2]) - 1][col];
  },
  XLOOKUP: (a) => {
    const at = find(grid(a[1]).flat(), single(a[0]), 0);
    return at >= 0 ? (grid(a[2]).flat()[at] ?? null) : a[3] === undefined ? fail("#N/A") : single(a[3]);
  },
  MATCH: (a) => need(find(grid(a[1]).flat(), single(a[0]), num(a[2], 1))) + 1,
  INDEX: (a) => {
    const table = grid(a[0]);
    const line = table.length === 1 && a[2] === undefined;
    const [row, col] = line ? [0, num(a[1]) - 1] : [num(a[1]) - 1, num(a[2], 1) - 1];
    return table[row]?.[col] === undefined ? fail("#REF!") : table[row][col];
  },
  ROWS: (a) => grid(a[0]).length,
  COLUMNS: (a) => grid(a[0])[0].length,
  LEFT: (a) => str(a[0]).slice(0, num(a[1], 1)),
  RIGHT: (a) => (num(a[1], 1) ? str(a[0]).slice(-num(a[1], 1)) : ""),
  MID: (a) => str(a[0]).slice(num(a[1]) - 1, num(a[1]) - 1 + num(a[2])),
  LEN: (a) => str(a[0]).length,
  TRIM: (a) => str(a[0]).trim().replace(/ +/g, " "),
  UPPER: (a) => str(a[0]).toUpperCase(),
  LOWER: (a) => str(a[0]).toLowerCase(),
  PROPER: (a) => str(a[0]).toLowerCase().replace(/(^|[^\p{L}])(\p{L})/gu, (_, before: string, letter: string) => before + letter.toUpperCase()),
  CONCAT: (a) => flat(a).map((value) => str(value)).join(""),
  CONCATENATE: (a) => flat(a).map((value) => str(value)).join(""),
  TEXTJOIN: (a) => flat(a.slice(2)).map((value) => str(value)).filter((text) => text || !truth(single(a[1]))).join(str(a[0])),
  SUBSTITUTE: (a) => (str(a[1]) ? str(a[0]).split(str(a[1])).join(str(a[2])) : str(a[0])),
  SEARCH: (a) => {
    const at = str(a[1]).toLowerCase().indexOf(str(a[0]).toLowerCase(), num(a[2], 1) - 1);
    return at < 0 ? fail("#VALUE!") : at + 1;
  },
  FIND: (a) => {
    const at = str(a[1]).indexOf(str(a[0]), num(a[2], 1) - 1);
    return at < 0 ? fail("#VALUE!") : at + 1;
  },
  REPT: (a) => str(a[0]).repeat(Math.min(500, Math.max(0, num(a[1])))),
  VALUE: (a) => num(a[0]),
  TODAY: () => {
    const now = new Date();
    return dateNumber(now.getFullYear(), now.getMonth() + 1, now.getDate());
  },
  DATE: (a) => dateNumber(num(a[0]), num(a[1]), num(a[2])),
  YEAR: (a) => numberDate(num(a[0])).getUTCFullYear(),
  MONTH: (a) => numberDate(num(a[0])).getUTCMonth() + 1,
  DAY: (a) => numberDate(num(a[0])).getUTCDate(),
  WEEKDAY: (a) => {
    const day = numberDate(num(a[0])).getUTCDay();
    return num(a[1], 1) === 2 ? ((day + 6) % 7) + 1 : day + 1;
  },
  DAYS: (a) => num(a[0]) - num(a[1]),
  EOMONTH: (a) => {
    const day = numberDate(num(a[0]));
    return dateNumber(day.getUTCFullYear(), day.getUTCMonth() + 2 + num(a[1]), 0);
  },
  PMT: (a) => {
    const [rate, count, value] = [num(a[0]), num(a[1]), num(a[2])];
    return fix(rate ? (-value * rate) / (1 - (1 + rate) ** -count) : -value / count);
  },
  ISBLANK: (a) => (Array.isArray(a[0]) ? a[0][0][0] : a[0]) === null,
  ISNUMBER: (a) => typeof (Array.isArray(a[0]) ? a[0][0][0] : a[0]) === "number",
  ISERROR: (a) => isFail(Array.isArray(a[0]) ? a[0][0][0] : a[0]),
};
export const FUNCTION_NAMES = [...Object.keys(FUNCTIONS), "IF", "IFS", "IFERROR"].sort();
const NEEDS: Record<string, number> = { TODAY: 0, VLOOKUP: 3, HLOOKUP: 3, XLOOKUP: 3, MATCH: 2, COUNTIF: 2, SUMIF: 2, SUMIFS: 3, DATE: 3, PMT: 3, MID: 3, MOD: 2, POWER: 2, INDEX: 2, LARGE: 2, SMALL: 2, RANK: 2, DAYS: 2 };

// ------------------------------------------------------------------ computing

/** Computes on demand and remembers. Make a new one after each change. */
export class Calc {
  private seen: Array<Map<string, Value>>;
  private names: Map<string, number>;
  private depth = 0;
  private deep: Array<[number, string]> = [];

  constructor(private sheets: SheetData[]) {
    this.seen = sheets.map(() => new Map());
    this.names = new Map(sheets.map((sheet, index) => [sheet.name.toLowerCase(), index]));
    const formulas = sheets.flatMap((sheet, index) =>
      Object.keys(sheet.cells)
        .filter((key) => sheet.cells[key].v?.[0] === "=")
        .map((key) => [index, ...(readAddress(key) as [number, number])] as const)
    );
    // From the top down, so that a long running total never goes deep.
    formulas.sort((a, b) => a[1] - b[1] || a[2] - b[2]);
    formulas.forEach((place) => this.value(...place));
    if (!this.deep.length) return;
    // A total at the top that asks for the last row goes too deep. The innermost cell comes first in the list.
    const again = this.deep;
    this.deep = [];
    again.forEach(([index, key]) => this.seen[index].delete(key));
    again.forEach(([index, key]) => this.value(index, ...(readAddress(key) as [number, number])));
  }

  value(sheet: number, row: number, col: number): Value {
    const key = address(row, col);
    const cell = this.sheets[sheet].cells[key];
    const raw = cell?.v;
    if (!raw) return null;
    if (cell.f === "text") return raw;
    if (raw[0] !== "=" || raw.length < 2) return readTyped(raw).value;
    const known = this.seen[sheet].get(key);
    if (known !== undefined) return known;
    // Until it is done, a cell that asks for itself gets this.
    this.seen[sheet].set(key, fail("#CIRC!"));
    let result: Value;
    if (this.depth > 800) result = fail("#DEEP!");
    else {
      this.depth += 1;
      try {
        const node = parsed(raw);
        const out = "t" in node ? this.run(node, sheet) : node;
        result = Array.isArray(out) ? (out[0]?.[0] ?? null) : out;
        if (result === null) result = 0;
        if (typeof result === "number") result = Number.isFinite(result) ? result : fail("#NUM!");
      } catch (error) {
        result = isFail(error) ? error : fail("#ERROR!");
      }
      this.depth -= 1;
    }
    if (isFail(result) && result.error === "#DEEP!") this.deep.push([sheet, key]);
    this.seen[sheet].set(key, result);
    return result;
  }

  text(sheet: number, row: number, col: number, lang: "vi" | "en"): string {
    const cell = this.sheets[sheet].cells[address(row, col)];
    if (!cell?.v) return "";
    const value = this.value(sheet, row, col);
    return show(value, cell.f || autoFormat(cell.v), lang);
  }

  private at(ref: Ref, home: number): number {
    if (ref.sheet === null) return home;
    const index = this.names.get(ref.sheet.toLowerCase());
    if (index === undefined) throw fail("#REF!");
    return index;
  }

  private run(node: Node, home: number): Arg {
    switch (node.t) {
      case "val":
        return node.value;
      case "ref": {
        const sheet = this.at(node.ref, home);
        return this.value(sheet, node.ref.row, node.ref.col);
      }
      case "range": {
        const sheet = this.at(node.from, home);
        const { rows, cols } = this.sheets[sheet];
        const [top, bottom] = [Math.min(node.from.row, node.to.row), Math.min(rows - 1, Math.max(node.from.row, node.to.row))];
        const [left, right] = [Math.min(node.from.col, node.to.col), Math.min(cols - 1, Math.max(node.from.col, node.to.col))];
        const out: Value[][] = [];
        for (let row = top; row <= bottom; row += 1) {
          const line: Value[] = [];
          for (let col = left; col <= right; col += 1) line.push(this.value(sheet, row, col));
          out.push(line);
        }
        return out.length && out[0].length ? out : [[null]];
      }
      case "neg":
        return -toNumber(single(this.run(node.node, home)));
      case "pct":
        return toNumber(single(this.run(node.node, home))) / 100;
      case "bin":
        return this.join(node.op, single(this.run(node.left, home)), single(this.run(node.right, home)));
      case "call":
        return this.call(node.name, node.args, home);
    }
  }

  private join(op: string, left: Value, right: Value): Value {
    if (op === "&") return str(left) + str(right);
    if (LEVEL[op] === 1) {
      const order = compare(left, right);
      return op === "=" ? order === 0 : op === "<>" ? order !== 0 : op === "<" ? order < 0 : op === ">" ? order > 0 : op === "<=" ? order <= 0 : order >= 0;
    }
    const [a, b] = [toNumber(left), toNumber(right)];
    if (op === "+") return a + b;
    if (op === "-") return a - b;
    if (op === "*") return a * b;
    if (op === "/") return b === 0 ? fail("#DIV/0!") : a / b;
    return fix(a ** b);
  }

  private call(name: string, args: Node[], home: number): Arg {
    // These three do not compute the branches they do not need.
    if (name === "IF") {
      if (args.length < 2) throw fail("#ERROR!");
      if (truth(single(this.run(args[0], home)))) return this.run(args[1], home);
      return args[2] ? this.run(args[2], home) : false;
    }
    if (name === "IFS") {
      for (let at = 0; at + 1 < args.length; at += 2) if (truth(single(this.run(args[at], home)))) return this.run(args[at + 1], home);
      return fail("#N/A");
    }
    const safe = (node: Node): Arg => {
      try {
        return this.run(node, home);
      } catch (error) {
        if (isFail(error)) return error;
        throw error;
      }
    };
    if (name === "IFERROR") {
      const first = args[0] ? safe(args[0]) : null;
      return isFail(Array.isArray(first) ? first[0][0] : first) ? (args[1] ? this.run(args[1], home) : null) : first;
    }
    const run = Object.prototype.hasOwnProperty.call(FUNCTIONS, name) ? FUNCTIONS[name] : undefined;
    if (!run) throw fail("#NAME?");
    if (args.length < (NEEDS[name] ?? 1)) throw fail("#ERROR!");
    const lenient = name === "ISERROR" || name === "COUNT" || name === "COUNTA";
    return run(args.map((arg) => (lenient ? safe(arg) : this.run(arg, home))));
  }
}

/** The format that fits when the person chose none. */
export function autoFormat(raw: string): string | undefined {
  if (raw[0] === "=") return /^=\s*(TODAY|DATE|EOMONTH)\s*\(/i.test(raw) ? "date" : undefined;
  return readTyped(raw).format;
}

// ------------------------------------------------------------------ moving references

type Place = { row: number; col: number };
type Place2 = [number, number];
/** Stands for every row of a column. No change of rows reaches it. */
const WHOLE = -1;

/** Rewrite each reference. The change gets the sheet name in front of it, if any, and returns null for a lost cell. */
function mapRefs(formula: string, change: (place: Place, lock: { row: boolean; col: boolean }, sheet: string | null, end: "from" | "to" | "one") => Place | null): string {
  if (formula[0] !== "=") return formula;
  let list: Token[];
  try {
    list = tokens(formula.slice(1));
  } catch {
    return formula;
  }
  let out = "";
  let last = 0;
  const source = formula.slice(1);
  let sheet: string | null = null;
  list.forEach((token, index) => {
    const bang = token.text.lastIndexOf("!");
    if (token.kind === "cols") {
      const [first, end] = token.text.slice(bang + 1).split(":");
      const name = bang < 0 ? null : readRef(`${token.text.slice(0, bang + 1)}A1`).sheet;
      const ends = [[first, "from"], [end, "to"]] as const;
      const moved = ends.map(([text, side]) => {
        const lock = { col: text[0] === "$", row: true };
        const place = change({ row: WHOLE, col: (readAddress(`${text}1`) as Place2)[1] }, lock, name, side);
        return place && place.col >= 0 ? `${lock.col ? "$" : ""}${columnName(place.col)}` : null;
      });
      out += source.slice(last, token.start) + token.text.slice(0, bang + 1) + (moved.includes(null) ? "#REF!" : moved.join(":"));
      last = token.start + token.text.length;
      return;
    }
    if (token.kind !== "ref") return;
    const body = token.text.slice(bang + 1);
    const ref = readRef(token.text);
    const end = list[index - 1]?.text === ":" ? "to" : list[index + 1]?.text === ":" ? "from" : "one";
    if (end !== "to") sheet = ref.sheet;
    const lock = { col: body[0] === "$", row: /\$\d/.test(body) };
    const moved = change(ref, lock, sheet, end);
    const text = moved && moved.row >= 0 && moved.col >= 0 ? `${lock.col ? "$" : ""}${columnName(moved.col)}${lock.row ? "$" : ""}${moved.row + 1}` : "#REF!";
    out += source.slice(last, token.start) + token.text.slice(0, bang + 1) + text;
    last = token.start + token.text.length;
  });
  return `=${out}${source.slice(last)}`;
}

/** The formula as it reads in a cell this far from where it was: a copy or a fill. */
export const movedFormula = (formula: string, rows: number, cols: number) =>
  mapRefs(formula, (place, lock) => ({ row: lock.row ? place.row : place.row + rows, col: lock.col ? place.col : place.col + cols }));

/** After rows or columns were added (count above 0) or taken away (below 0) at a place on one sheet. */
export function shiftedFormula(formula: string, home: string, changed: string, axis: "row" | "col", at: number, count: number): string {
  return mapRefs(formula, (place, _lock, sheet, end) => {
    if ((sheet ?? home).toLowerCase() !== changed.toLowerCase()) return place;
    const now = place[axis];
    if (now === WHOLE) return place;
    if (count > 0) return now >= at ? { ...place, [axis]: now + count } : place;
    const gone = -count;
    if (now >= at + gone) return { ...place, [axis]: now - gone };
    if (now < at) return place;
    // The end of a range moves to the nearest row that is left.
    if (end === "from") return { ...place, [axis]: at };
    if (end === "to") return { ...place, [axis]: at - 1 };
    return null;
  });
}

export function renamedFormula(formula: string, from: string, to: string): string {
  if (formula[0] !== "=" || !formula.includes("!")) return formula;
  const quoted = `'${to.replace(/'/g, "''")}'!`;
  return formula
    .split(/("(?:[^"]|"")*")/)
    .map((part, index) => (index % 2 ? part : part.replace(new RegExp(SHEET, "gu"), (name) => (name.slice(0, -1).replace(/^'|'$/g, "").replace(/''/g, "'").toLowerCase() === from.toLowerCase() ? quoted : name))))
    .join("");
}
