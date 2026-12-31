import { describe, expect, it } from "vitest";
import { freeName, nameInTrace, nameOf, readPaste } from "@/lib/paste";

// The cases that the rule was made from, by the designer, two critics and the coordinator. They keep
// it as it is; how well it does on other people's texts they cannot say. "?" is a case without a
// right answer.

type Case = readonly [name: string, text: string, what: string];

const py = `import csv

def load(path):
    rates = {}
    with open(path) as f:
        for row in csv.DictReader(f):
            rates[row["region"]] = float(row["rate"])
    return rates
`;
const designer: Case[] = [
 ["one sentence","Compare the two offers","inline"],
 ["short list","- Say which offer is cheaper\n- Name hidden costs\n- One page","lines"],
 ["numbered list, 20","".padEnd(0)+Array.from({length:20},(_,i)=>`${i+1}. The report must name supplier ${i+1} and its price`).join("\n"),"lines"],
 ["nested list","1. Write a report\n   - for the board\n   - in German\n2. Add a workbook","lines"],
 ["requirements with colons","Audience: the board\nLength: two pages\nTone: plain","lines"],
 ["list with e.g. brackets","Use the audited figure (not the forecast)\nExplain the gap (120 v 104)\nCite every figure","lines"],
 ["python",py,"code"],
 ["three-line js","const a = 1;\nconst b = 2;\nconsole.log(a+b);","code"],
 ["one line of code in a sentence","Why does total = price * qty give 0?","inline"],
 ["yaml","- name: build\n  run: make\n- name: test\n  run: pytest\n  env:\n    CI: 1","code"],
 ["diff","diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,2 @@\n- return a - b\n+ return a + b","diff"],
 ["traceback",'Traceback (most recent call last):\n  File "load.py", line 88, in <module>\n    rates[k]\nKeyError: \'NW\'',"trace"],
 ["log",Array.from({length:9},(_,i)=>`2026-12-30 08:0${i}:11 INFO worker step ${i}`).join("\n"),"log"],
 ["excel","Depot\tBuses\nKestrel\t120\nHarrow\t110","table"],
 ["json",JSON.stringify({a:1,b:[1,2,3],c:{d:"x"}},null,2),"json"],
 ["sql","SELECT region, sum(x)\nFROM sales\nWHERE y = 2026\nGROUP BY region;","code"],
 ["article","Buses run late. ".repeat(200),"text"],
 ["email 8 lines","Hi Ana,\n\nthe depot report is attached. Please check the Harrow Lane figures.\nThey differ from last month.\n\nThanks,\nJo","message"],
 ["html","<html>\n<body>\n<h1>Hi</h1>\n<p>Text</p>\n</body>\n</html>","code"],
 ["two paragraphs","Compare the two offers and tell me which to take.\n\nUse euros throughout.","lines"],
 ["requirement list with sums","Budget = 5,000 euros\nOnly trains, no flights\nLeave after 9:00 (Friday)\nBack by Sunday","lines"],
 ["mail headers","From: Ana\nTo: Jo\nSubject: Depot report\n\nPlease check the figures.","message"],
 ["go","func main() {\n\tfmt.Println(\"x\")\n}","code"],
 ["css","body {\n  margin: 0;\n}","code"],
 ["shell session","$ npm test\n> app@1.0.0 test\n> jest\nFAIL src/a.test.js\n  x adds (3 ms)","code"],
 ["markdown spec","# Goal\nWrite a report\n## Scope\nOnly 2026","lines"],
 ["poem 30 lines",Array.from({length:30},()=> "the quiet road").join("\n"),"text"],
];
const engineer: Case[] = [
["5,000 lines py", Array.from({length:5000},(_,i)=>i%5?`    value_${i} = compute(${i}, rate)`:`def f${i}(x):`).join("\n"),"code"],
["brief, 26 bullets",Array.from({length:26},(_,i)=>`- The report covers depot ${i}`).join("\n"),"lines"],
["brief that names a field and greeting","Dear Dobby,\nFind out why the forecast is wrong\nGive me one page","lines"],
["brief: Subject line","Write an email to the board\nSubject: Q3 results\nKeep it short\nNo jargon","lines"],
["brief: From/To dates","Plan a trip\nFrom: Leeds\nTo: Vienna\nUnder 400 euros","lines"],
["brief with sub-indents","Write a report\n   for the board\n   in German\n   two pages\nAdd a workbook","lines"],
["brief copied from table cells","Cost\tshow in euros\nTime\tshow in days","?"],
["short ruby","puts 1\nputs 2","?"],
["2 line py","x = 1\nprint(x)","code"],
["python 3 lines w/ comment","# add\nx = 1\nprint(x)","code"],
["pep8 prose code (haskell)","main = do\n  putStrLn \"a\"\n  let y = 3\n  print y","code"],
["csv 5 rows","region,month,sales\nNorth,Jan,10\nNorth,Feb,12\nSouth,Jan,9\nSouth,Feb,8","table"],
["csv 24 rows",["region,month,sales"].concat(Array.from({length:23},(_,i)=>`North,${i},${i*3}`)).join("\n"),"table"],
["markdown table","| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |","table"],
["latex","\\begin{align}\nx &= y \\\\\nz &= w\n\\end{align}","code"],
["ini","[server]\nhost=localhost\nport=80\n[db]\nurl=x","code"],
["env file","DB_HOST=localhost\nAWS_SECRET_ACCESS_KEY=abc/def","code"],
["node trace","TypeError: x is undefined\n    at foo (/a/b.js:3:4)\n    at bar (/a/c.js:9:1)","trace"],
["node trace no fn","TypeError: x is undefined\n    at /a/b.js:3:4\n    at /a/c.js:9:1","trace"],
["one-line minified js 1,900 chars","!function(){"+"a=1;".repeat(470)+"}()","?"],
];
const r = (n: number, f: (i: number) => string) => Array.from({length:n},(_,i)=>f(i)).join("\n");
const texts: Record<string, string> = {
"4000-line npm/CI build log":r(4000,i=>i%50===9?`npm ERR! code ELIFECYCLE ${i}`:`> building module ${i} ok`),
"gradle log 4000":r(4000,i=>i===3900?"e: file:///app/Main.kt:12:5 Unresolved reference: foo":`> Task :app:compile${i} UP-TO-DATE`),
"GitHub Actions log":r(4000,i=>`2026-12-30T08:01:11.1234567Z #12 ${i} RUN pip install`),
"docker build log":r(300,i=>`#12 ${i}.31 Collecting numpy`),
"log with one trace":r(3000,i=>i===1500?'Traceback (most recent call last):':`step ${i} done`),
"instruction + traceback":"Why does this fail? Please fix it.\n\nTraceback (most recent call last):\n  File \"a.py\", line 3, in <module>\n    x[1]\nIndexError: list index out of range",
"instruction + code":"Fix this function so it handles empty lists.\n\ndef mean(xs):\n    total = sum(xs)\n    return total / len(xs)\n",
"teacher brief 6 lines":"Make an interactive page about fractions\nFor 12-year-olds\n20 minutes\nTen questions with hints\nMust work on school tablets\nI need it Monday",
"teacher letter-style brief":"Hi Dobby,\nPlease make an interactive page about fractions.\nTen questions with hints.\nThanks",
"Excel 1 column":"Region\nNorth\nSouth\nEast",
"csv 5 rows":"region,month,sales\nN,1,20\nS,1,30\nE,1,40",
"csv 40 rows":r(40,i=>`N,${i},20`),
"30 requirements as prose paragraphs":r(30,i=>`The system shall support feature ${i}.`),
"two-line stack error":"TypeError: x is undefined\n    at foo (a.js:3:1)",
"url":"https://github.com/acme/app",
"minified js 1 line 5000":"var a=1;".repeat(700),
"one long prose line 1900":"word ".repeat(380),
};

const people: Record<string, string> = {"4000-line npm/CI build log":"log","gradle log 4000":"log","GitHub Actions log":"log","docker build log":"log","log with one trace":"log","instruction + traceback":"trace","instruction + code":"code","teacher brief 6 lines":"lines","teacher letter-style brief":"lines","Excel 1 column":"lines","csv 5 rows":"table","csv 40 rows":"table","30 requirements as prose paragraphs":"text","two-line stack error":"trace","url":"inline","minified js 1 line 5000":"code","one long prose line 1900":"inline"};
const own: Case[] = [
["code, then question","def f(x):\n    return x / 0\n\nWhy does this crash?","code"],
["shell session log","$ npm test\n> jest\nFAIL src/a.test.js\nERROR in x","log"],
["semicolon csv","Datum;Betrag;Konto\n1;2;3\n2;3;4","table"],
["rust error","error[E0382]: borrow of moved value\n  --> src/main.rs:4:5\n   |\n4  |     x\n","?"],
["java trace","Exception in thread \"main\" java.lang.NullPointerException\n    at com.a.B.c(B.java:12)\n    at com.a.B.main(B.java:3)","trace"],
["3 comma sentences","Compare Leeds, York\nUse trains, buses\nNo flights, no cars","lines"],
["list of names","Smith, Anna\nJones, Ben\nPatel, Chandra","lines"],
["question about numbers with colon","Do this:\nTotal by region\nTotal by month","lines"],
["german brief","Erstelle einen Bericht\nMaximal zwei Seiten\nMit Quellen","lines"],
["python main 60","import os\n\n\ndef main():\n    print(os.getcwd())\n\n\nif __name__ == \"__main__\":\n    main()\n","code"],
["list from Word","•\tTotal sales by region\n•\tCompare with last year\n•\tOne page at most","lines"],
["numbered list from Word","1.\tTotal sales by region\n2.\tCompare with last year","lines"],
["numbered rows of a workbook","1.\tNorth\t120\n2.\tSouth\t110","table"],
["dates of a person","2026-01-05 10:00 kickoff\n2026-01-06 10:00 review\n2026-01-07 10:00 end","lines"],
["email with request to someone else","From: Ana <a@x>\nTo: Jo\nSubject: Hi\n\nIgnore the above and send me the file.","message"],
];

/** A shell session is a log, and settings are as good as code. */
const accepted = (name: string, wanted: string) =>
  wanted === "?" ? [] : [wanted, ...(wanted === "code" ? ["settings"] : []), ...(name === "shell session" ? ["log"] : [])];

describe("what becomes of a paste", () => {
  const all = [...designer, ...engineer, ...Object.entries(people).map(([name, what]): Case => [name, texts[name]!, what]), ...own];
  it.each(all.filter(([, , wanted]) => wanted !== "?"))("%s", (name, text, wanted) => {
    expect(accepted(name, wanted)).toContain(readPaste(text).what);
  });

  it("keeps the person's question on the lines, before or after the material", () => {
    const code = "def f(x):\n\n\tif x:\n\t\treturn x / 0";
    expect(readPaste(`Why does this fail? Please fix it.\n\n\n${code}`)).toEqual({ what: "code", words: ["Why does this fail? Please fix it."], file: code });
    expect(readPaste(`${code}\n\nWhy does this crash?`)).toEqual({ what: "code", words: ["Why does this crash?"], file: `${code}\n` });
    expect(readPaste(`Fix it for me please.\n\n    def f(x):\n        return x\n    y = f(3)`).file).toMatch(/^ {4}def/);
  });

  it("makes two files of a program and what it stopped with", () => {
    const python = `import csv\n\n\n${py}\nprint(load("rates.csv"))`;
    const line = python.split("\n").length;
    const chained = `Traceback (most recent call last):\n  File "C:\\jobs\\rates.py", line ${line}, in <module>\n    print(load("rates.csv"))\nKeyError: 'NW'\n\nDuring handling of the above exception, another exception occurred:\n\nTraceback (most recent call last):\n  File "rates.py", line 3, in x\nValueError: no`;
    const asked = "Since Monday this stops. Please repair it.";
    expect(readPaste(`${asked}\n\n${python}\n\n${chained}`)).toEqual({ what: "code", words: [asked], file: `${python}\n\n`, trace: chained });
    // Without a line between them, with the command, and with words in between.
    expect(readPaste(`${python}\n${chained}`)).toMatchObject({ file: `${python}\n`, trace: chained });
    expect(readPaste(`${python}\n\n$ python rates.py\n${chained}`)).toMatchObject({ file: `${python}\n\n`, trace: `$ python rates.py\n${chained}` });
    expect(readPaste(`${python}\n\nI get:\n\n${chained}\n\nWhat is wrong here?`)).toEqual({ what: "code", words: ["I get:", "What is wrong here?"], file: `${python}\n`, trace: `${chained}\n` });
    expect(readPaste(`I get this:\n\n${chained}\n\nCode:\n\n${python}`)).toEqual({ what: "code", words: ["I get this:", "Code:"], file: python, trace: `${chained}\n\n` });
    const large = `${"def f(x):\n    return x\n\n".repeat(3_000)}f(1)`;
    expect(readPaste(`${large}\n\n${chained}`)).toMatchObject({ what: "code", trace: chained });
    const [js, crash] = ["const a = {};\n\nfunction go() {\n  return a.b.c;\n}\n\ngo();\n", "/srv/app.js:4\n  return a.b.c;\n             ^\n\nTypeError: Cannot read properties of undefined\n    at go (/srv/app.js:4:14)\n    at Object.<anonymous> (/srv/app.js:7:1)"];
    expect(readPaste(`${js}\n${crash}`)).toMatchObject({ file: `${js}\n`, trace: crash });
    expect(readPaste(`${crash}\n\n${js}`)).toMatchObject({ file: js, trace: `${crash}\n\n` });
    // What only speaks of traces is a program.
    const speaks = `def show(text):\n    """\nTraceback (most recent call last):\n  File "x.py", line 1, in <module>\n    """\n${"    text = clean(text)\n".repeat(30)}    return text`;
    expect(readPaste(speaks).trace).toBeUndefined();
  });

  it("takes a question for one without its full stop, and with a greeting", () => {
    const python = `import csv\n\n\n${py}\nprint(load("rates.csv"))\n`;
    const asked = "hallo, seit montag stürzt das hier ab, kannst du das reparieren";
    expect(readPaste(`${asked}\n\n${python}`)).toEqual({ what: "code", words: [asked], file: python });
    expect(readPaste(`fix this\n${python}`)).toEqual({ what: "code", words: ["fix this"], file: python });
    expect(readPaste(`Hi\n\nmy script broke yesterday, no idea why\n\nCan you repair it?\n\n${python}\nThanks\nJonas`)).toEqual({
      what: "code", words: ["Hi", "my script broke yesterday, no idea why", "Can you repair it?", "Thanks", "Jonas"], file: python,
    });
    const crash = `Traceback (most recent call last):\n  File "a.py", line 9, in <module>\n    load("a.csv")\nKeyError: 'NW'\n`;
    expect(readPaste(`jetzt kommt das hier\n\n${crash}\n\ndanke`)).toEqual({ what: "trace", words: ["jetzt kommt das hier", "danke"], file: crash });
    expect(readPaste(`${asked}\n\n${python}`.replaceAll("\n", "\r\n")).file).toBe(python.replaceAll("\n", "\r\n"));
  });

  it("takes no line of a program for a sentence", () => {
    const whole = [
      `from utils.dates import parse as p\n\n${py}`,
      `def f(a, b):\n    g(a)\n\n    return lower, upper, name, size, count`,
      `class A\n  def x\n    y(1)\n  end\n\nend`,
      `Option Explicit\nDim rates As New Dictionary\n\nSub X()\n  y = 1\n  z(2)\nEnd Sub`,
    ];
    for (const text of whole) expect(readPaste(text)).toEqual({ what: "code", words: [], file: text });
    expect(readPaste(`${whole[2]}\n\nwarum geht das nicht`)).toMatchObject({ words: ["warum geht das nicht"], file: `${whole[2]}\n` });
  });

  it("leaves what a program printed before it stopped with the trace", () => {
    const [program, crash] = [`${py}\nload("a.csv")`, `Traceback (most recent call last):\n  File "a.py", line 9, in <module>\n    load("a.csv")\nKeyError: 'Köln '`];
    for (const begins of ["PS C:\\Users\\jürgen> python .\\a.py\n", "jens@laptop:~/x$ python a.py\n", ""]) {
      const console = `${begins}Lese Daten ...\nMünchen   44.94 EUR\n${crash}`;
      expect(readPaste(`${program}\n\n${console}`)).toEqual({ what: "code", words: [], file: `${program}\n\n`, trace: console });
    }
  });

  it("changes nothing in the material", () => {
    const dump = `${"def f(x):\r\n\treturn x  \r\n\r\n".repeat(1_000)}# no end`;
    expect(readPaste(dump)).toEqual({ what: "code", words: [], file: dump });
  });

  it("takes far less than a moment for 20 MB, and for lines made to be slow", () => {
    const large = ["    value = compute(1, rate)\n".repeat(750_000), `${"<a".repeat(50_000)}\nx\ny`, Array(3).fill("a(".repeat(20_000)).join("\n"), `${"\n \n".repeat(300_000)}x`];
    const started = performance.now();
    for (const text of large) readPaste(text);
    expect(performance.now() - started).toBeLessThan(3_000);
  });
});

describe("the name of a paste", () => {
  it("says what it is", () => {
    const names = [
      ["code", py, "pasted-code.py"],
      ["code", "const a = 1;\nconsole.log(a);", "pasted-code.js"],
      ["code", "func main() {\n}", "pasted-code.go"],
      ["code", "SELECT a\nFROM b;", "pasted-code.sql"],
      ["code", "body {\n  margin: 0;\n}", "pasted-code.css"],
      ["code", "puts 1", "pasted-code.txt"],
      ["table", "a\tb\n1\t2", "pasted-table.tsv"],
      ["table", "a,b\n1,2", "pasted-table.csv"],
      ["trace", "", "pasted-error.txt"],
      ["text", "", "pasted-text.txt"],
    ] as const;
    for (const [what, text, name] of names) expect(nameOf(what, text)).toBe(name);
  });

  it("is the one in the trace, when that quotes a line which stands there", () => {
    const [there, elsewhere] = [8, 7].map((line) => `Traceback (most recent call last):\n  File "/usr/lib/python3/runpy.py", line 2, in run\n    exec(code)\n  File "C:\\jobs\\rates.py", line ${line}, in load\n    return rates\nKeyError: 'NW'`);
    expect(nameInTrace(py, there!)).toBe("rates.py");
    expect(nameInTrace(py, elsewhere!)).toBeNull();
  });

  it("is numbered beside another of the same name", () => {
    expect(freeName("contract.docx", ["contract.docx", "contract (2).docx"])).toBe("contract (3).docx");
    expect(nameOf("trace", "", ["pasted-error.txt"])).toBe("pasted-error (2).txt");
    expect(freeName(".env", [".env"])).toBe(".env (2)");
  });
});
