"""Převod vývojového diagramu na kód v Pythonu – bez AI, okamžitě a deterministicky.

Diagram je slovník::

    {"nodes": [{"id": 1, "type": "start", "text": "Začátek"}, ...],
     "edges": [{"src": 1, "dst": 2, "label": ""}, ...],
     "input_type": "int" | "float" | "str"}

Typy bloků: start, end, process (příkaz), input (vstup), output (výstup),
decision (rozhodnutí; dvě šipky s popisem "ano" / "ne").

Algoritmus pozná strukturované konstrukce:
* rozhodnutí, jehož větve se zase spojí  ->  if / elif / else
* rozhodnutí, do kterého se vrací šipka  ->  while podmínka:
* šipka zpět z rozhodnutí na dřívější blok -> while True: … if …: break
Bloky, jejichž text není platný Python, převede na komentář TODO a ohlásí je
(pak je dokončí AI). Diagram, který nejde převést strukturovaně (např. skok
ven z cyklu), vyvolá NotStructured.
"""

import ast
import keyword
import re


class NotStructured(Exception):
    """Diagram nejde převést na strukturovaný kód (if/while) bez AI."""


class DiagramError(Exception):
    """Diagram je neúplný (chybí začátek, šipka …) – zpráva je pro uživatele."""


TYPE_NAMES = {"start": "Začátek", "end": "Konec", "process": "Příkaz", "input": "Vstup",
              "output": "Výstup", "decision": "Rozhodnutí"}

_IN_PREFIX = re.compile(r"^\s*(načti|nacti|načíst|zadej|zadání|vstup|input|čti|cti|read)\b\s*:?\s*", re.I)
_OUT_PREFIX = re.compile(r"^\s*(vypiš|vypis|vypsat|výstup|vystup|tisk|tiskni|zobraz|print|output|write)\b\s*:?\s*",
                         re.I)


# ---------------------------------------------------------------------------
# Úprava textu z bloků na Python
# ---------------------------------------------------------------------------
def _common(text):
    t = text.strip()
    for a, b in (("≠", "!="), ("<>", "!="), ("≤", "<="), ("=<", "<="), ("≥", ">="), ("=>", ">="),
                 ("×", "*"), ("·", "*"), ("÷", "/"), ("←", "="), (":=", "="), ("–", "-"), ("−", "-"),
                 ("„", '"'), ("“", '"'), ("”", '"'), ("‚", "'"), ("‘", "'"), ("’", "'")):
        t = t.replace(a, b)
    t = re.sub(r"\bmod\b", "%", t, flags=re.I)
    t = re.sub(r"\bdiv\b", "//", t, flags=re.I)
    t = re.sub(r"\b(AND|a zároveň|a zaroven|a současně)\b", "and", t)
    t = re.sub(r"\b(OR|nebo)\b", "or", t)
    t = re.sub(r"\b(NOT|není pravda, že)\s+", "not ", t)
    t = re.sub(r"\b(pravda|PRAVDA|TRUE|true)\b", "True", t)
    t = re.sub(r"\b(nepravda|NEPRAVDA|FALSE|false)\b", "False", t)
    return t


def _valid(code, mode="exec"):
    try:
        ast.parse(code, mode=mode)
        return True
    except SyntaxError:
        return False


def condition(text):
    """Text rozhodnutí -> výraz. Vrací (výraz, ok)."""
    t = _common(text).rstrip("?").strip()
    t = re.sub(r"^(je|platí|plati|if|pokud|když|kdyz)\s+", "", t, flags=re.I)
    # samotné "=" v podmínce znamená porovnání
    t = re.sub(r"(?<![<>!=])=(?!=)", "==", t)
    return t, _valid(t, "eval")


def statements(text):
    """Text příkazu -> seznam řádků Pythonu. Vrací (řádky, ok)."""
    out = []
    ok = True
    for part in re.split(r"[\n;]+", text):
        p = _common(part).rstrip(";").strip()
        if not p:
            continue
        p = re.sub(r"^(\w+)\s*\+\+$", r"\1 += 1", p)
        p = re.sub(r"^(\w+)\s*--$", r"\1 -= 1", p)
        if not _valid(p):
            ok = False
        out.append(p)
    return out, ok


def _is_ident(name):
    return name.isidentifier() and not keyword.iskeyword(name)


def input_lines(text, input_type="int"):
    t = _common(text)
    if "input(" in t and _valid(t):
        return t.splitlines(), True
    t = _IN_PREFIX.sub("", t).strip()
    # "a, b" nebo "a b c" (jen krátké názvy); delší text bez čárek je slovní popis
    parts = [n.strip() for n in t.split(",")] if "," in t else t.split()
    names = [n for n in parts if n]
    if len(names) > 1 and "," not in t and any(len(n) > 2 for n in names):
        names = []
    if not names or not all(_is_ident(n) for n in names):
        return ["# TODO vstup: " + text.replace("\n", " ")], False
    conv = {"int": "int(input(%s))", "float": "float(input(%s))", "str": "input(%s)"}[input_type]
    return ["%s = %s" % (n, conv % repr("Zadej %s: " % n)) for n in names], True


def output_lines(text):
    t = _common(text)
    if t.startswith("print(") and _valid(t):
        return [t], True
    t = _OUT_PREFIX.sub("", t).strip()
    if not t:
        return ["print()"], True
    if _valid("print(%s)" % t):
        return ["print(%s)" % t], True
    return ["# TODO výstup: " + text.replace("\n", " ")], False


def _negate(cond):
    try:
        node = ast.parse(cond, mode="eval").body
    except SyntaxError:
        return "not (%s)" % cond
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return ast.unparse(node.operand)
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        inverse = {ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE, ast.LtE: ast.Gt,
                   ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In,
                   ast.Is: ast.IsNot, ast.IsNot: ast.Is}
        op = inverse.get(type(node.ops[0]))
        if op:
            node.ops = [op()]
            return ast.unparse(node)
    if isinstance(node, (ast.BoolOp, ast.IfExp, ast.Lambda, ast.NamedExpr)):
        return "not (%s)" % cond
    return "not " + cond


# ---------------------------------------------------------------------------
# Struktura diagramu
# ---------------------------------------------------------------------------
class _Graph:
    def __init__(self, diagram):
        self.nodes = {n["id"]: n for n in diagram.get("nodes", [])}
        self.input_type = diagram.get("input_type", "int")
        self.out = {nid: [] for nid in self.nodes}
        for e in diagram.get("edges", []):
            if e["src"] in self.nodes and e["dst"] in self.nodes:
                self.out[e["src"]].append(e)
        starts = [n for n in self.nodes.values() if n["type"] == "start"]
        if len(starts) != 1:
            raise DiagramError("Diagram musí mít právě jeden blok Začátek (má %d)." % len(starts))
        self.start = starts[0]["id"]
        if not any(n["type"] == "end" for n in self.nodes.values()):
            raise DiagramError("V diagramu chybí blok Konec.")
        for nid, n in self.nodes.items():
            k = len(self.out[nid])
            label = "„%s“" % (n.get("text") or TYPE_NAMES[n["type"]]).replace("\n", " ")
            if n["type"] == "end" and k:
                raise DiagramError("Z bloku Konec nesmí vést šipka.")
            if n["type"] == "decision" and k != 2:
                raise DiagramError("Z rozhodnutí %s musí vést dvě šipky (ano/ne), vede %d." % (label, k))
            if n["type"] not in ("end", "decision") and k != 1:
                raise DiagramError("Z bloku %s musí vést právě jedna šipka, vede %d." % (label, k))
        self.back_edges = self._find_back_edges()
        self.headers = {dst for _src, dst in self.back_edges}

    def succ(self, nid):
        return self.out[nid][0]["dst"]

    def branches(self, nid):
        a, b = self.out[nid]
        la, lb = (a.get("label") or "").lower(), (b.get("label") or "").lower()
        if la.startswith("n") or lb.startswith("a"):
            a, b = b, a
        return a["dst"], b["dst"]  # (ano, ne)

    def _find_back_edges(self):
        back, state = set(), {}
        stack = [(self.start, iter([e["dst"] for e in self.out[self.start]]))]
        state[self.start] = 1
        while stack:
            nid, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[nid] = 2
                stack.pop()
            elif state.get(nxt) == 1:
                back.add((nid, nxt))
            elif nxt not in state:
                state[nxt] = 1
                stack.append((nxt, iter([e["dst"] for e in self.out[nxt]])))
        return back

    def reach(self, start, stops):
        """BFS: {uzel: vzdálenost}; přes zarážky (stops) nepokračuje."""
        dist = {start: 0}
        queue = [start]
        while queue:
            nid = queue.pop(0)
            if nid in stops:
                continue
            for e in self.out[nid]:
                if e["dst"] not in dist:
                    dist[e["dst"]] = dist[nid] + 1
                    queue.append(e["dst"])
        return dist


_END = object()


class _Builder:
    def __init__(self, g):
        self.g = g
        self.active = set()
        self.exits = []  # cíle výskoku z rozpracovaných cyklů (pro break)
        self.problems = []
        self.steps = 0

    def _text(self, nid):
        return self.g.nodes[nid].get("text", "")

    def seq(self, nid, stops, first=False):
        """Vrátí (příkazy, kde_skončil). Příkaz = ("line", s) | ("if", c, body, orelse) | ("while", c, body).
        first=True: první blok se zpracuje, i když je mezi zarážkami (tělo obecného cyklu)."""
        body = []
        while nid is not _END and (nid not in stops or first):
            first = False
            self.steps += 1
            if self.steps > 20 * len(self.g.nodes) + 50:
                raise NotStructured("diagram obsahuje cyklus, který nejde převést")
            node = self.g.nodes[nid]
            kind = node["type"]
            if nid in self.g.headers and nid not in self.active:
                stmt, nid = self.loop(nid, stops)
                body.append(stmt)
                continue
            if kind == "end":
                return body, _END
            if kind == "start":
                nid = self.g.succ(nid)
                continue
            if kind == "decision":
                stmts, nid = self.branch(nid, stops)
                body.extend(stmts)
                continue
            if kind == "process":
                lines, ok = statements(self._text(nid))
            elif kind == "input":
                lines, ok = input_lines(self._text(nid), self.g.input_type)
            else:
                lines, ok = output_lines(self._text(nid))
            if not ok:
                self.problems.append(nid)
                lines = [l if l.startswith("#") or _valid(l) else "# TODO: " + l for l in lines]
            body.extend(("line", l) for l in lines)
            nid = self.g.succ(nid)
        return body, nid

    def _cond(self, nid):
        cond, ok = condition(self._text(nid))
        if not ok:
            self.problems.append(nid)
            return "True  # TODO podmínka: %s" % self._text(nid).replace("\n", " "), False
        return cond, True

    def loop(self, h, stops):
        g = self.g
        self.active.add(h)
        try:
            if g.nodes[h]["type"] == "decision":
                try:
                    stmt = self._while_loop(h, stops)
                except NotStructured:
                    stmt = None
                if stmt is not None:
                    return stmt
            try:
                return self._repeat_loop(h, stops)
            except NotStructured:
                return self._general_loop(h, stops)
        finally:
            self.active.discard(h)

    def _general_loop(self, h, stops):
        """Cyklus s výskokem uprostřed: while True: … if podmínka: break."""
        g = self.g
        latches = {src for src, dst in g.back_edges if dst == h}
        preds = {}
        for nid, edges in g.out.items():
            for e in edges:
                preds.setdefault(e["dst"], []).append(nid)
        loop_nodes, queue = {h}, list(latches)
        while queue:
            n = queue.pop()
            if n in loop_nodes:
                continue
            loop_nodes.add(n)
            queue.extend(preds.get(n, []))
        targets = {e["dst"] for n in loop_nodes for e in g.out[n] if e["dst"] not in loop_nodes}
        targets = {t for t in targets if g.nodes[t]["type"] != "end"} or targets
        if len(targets) > 1:
            raise NotStructured("z cyklu se vyskakuje na víc míst")
        exit_to = targets.pop() if targets else _END
        if exit_to is _END:
            body, end = self.seq(h, stops | {h}, first=True)
        else:
            self.exits.append(exit_to)
            try:
                body, end = self.seq(h, stops | {h, exit_to}, first=True)
            finally:
                self.exits.pop()
        if end == exit_to and exit_to is not _END:
            body.append(("line", "break"))
        elif end is _END:
            body.append(("line", "raise SystemExit"))
        elif end != h:
            raise NotStructured("tělo cyklu nekončí návratem na začátek")
        return ("while", "True", body), exit_to

    def _while_loop(self, h, stops):
        """Rozhodnutí na začátku cyklu: jedna větev se vrací zpět, druhá vede ven."""
        g = self.g
        yes, no = g.branches(h)
        yes_back = yes == h or h in g.reach(yes, stops | {h})
        no_back = no == h or h in g.reach(no, stops | {h})
        if yes_back == no_back:
            return None  # zkusí se cyklus s podmínkou na konci
        cond, ok = self._cond(h)
        body_start, exit_to = (yes, no) if yes_back else (no, yes)
        if not yes_back and ok:
            cond = _negate(cond)
        body, end = self.seq(body_start, stops | {h}) if body_start != h else ([], h)
        if end is _END:
            body.append(("line", "raise SystemExit"))
        elif end != h:
            raise NotStructured("z těla cyklu vede šipka ven")
        return ("while", cond, body or [("line", "pass")]), exit_to

    def _repeat_loop(self, h, stops):
        """Cyklus s podmínkou na konci: while True: … if podmínka: break."""
        g = self.g
        latches = [src for src, dst in g.back_edges if dst == h]
        if len(latches) != 1 or g.nodes[latches[0]]["type"] != "decision":
            raise NotStructured("cyklus nekončí rozhodnutím")
        d = latches[0]
        body, end = self.seq(h, stops | {d})
        if end != d:
            raise NotStructured("cyklus nekončí rozhodnutím")
        yes, no = g.branches(d)
        if yes == h:
            exit_to, exit_on_yes = no, False
        elif no == h:
            exit_to, exit_on_yes = yes, True
        else:
            raise NotStructured("rozhodnutí na konci cyklu se nevrací na jeho začátek")
        cond, ok = self._cond(d)
        if not exit_on_yes and ok:
            cond = _negate(cond)
        body.append(("if", cond, [("line", "break")], []))
        return ("while", "True", body), exit_to

    def branch(self, d, stops):
        """Rozhodnutí: najde blok, kde se větve spojí (if / else)."""
        g = self.g
        yes, no = g.branches(d)
        cond, ok = self._cond(d)
        ry, rn = g.reach(yes, stops), g.reach(no, stops)
        common = [n for n in ry if n in rn]
        merge = min(common, key=lambda n: (ry[n] + rn[n], ry[n])) if common else None
        stop = stops | ({merge} if merge is not None else set())
        yes_body, ye = self.seq(yes, stop) if yes != merge else ([], merge)
        no_body, ne = self.seq(no, stop) if no != merge else ([], merge)
        for e in (ye, ne):
            if e is not _END and e != merge and e not in stops:
                raise NotStructured("větve rozhodnutí se nespojují")
        x = self.exits[-1] if self.exits else None
        if x is not None and x in (ye, ne) and ye != ne:
            # jedna větev vyskakuje z cyklu -> break, druhá pokračuje
            if ye == x:
                yes_body.append(("line", "break"))
                nxt = ne
            else:
                no_body.append(("line", "break"))
                nxt = ye
            if nxt is _END:
                (no_body if ye == x else yes_body).append(("line", "raise SystemExit"))
                nxt = x
            if not yes_body and no_body:
                return [("if", _negate(cond) if ok else cond, no_body, [])], nxt
            return [("if", cond, yes_body or [("line", "pass")], no_body)], nxt
        if ye is _END and ne is _END:
            nxt = _END
        elif merge is not None and merge not in stops:
            nxt = merge
        else:  # každá větev pokračuje jinam (např. na začátek cyklu) – nemá být
            ends = {e for e in (ye, ne) if e is not _END}
            if len(ends) > 1:
                raise NotStructured("větve rozhodnutí vedou na různá místa")
            nxt = ends.pop()
        # větev, která skončí program, zatímco druhá pokračuje
        if nxt is not _END:
            if ye is _END:
                yes_body.append(("line", "raise SystemExit"))
            if ne is _END:
                no_body.append(("line", "raise SystemExit"))
        if not yes_body and no_body:
            stmts = [("if", _negate(cond) if ok else cond, no_body, [])]
        else:
            stmts = [("if", cond, yes_body or [("line", "pass")], no_body)]
        return stmts, nxt


def _render(stmts, depth=0):
    pad = "    " * depth
    out = []
    for s in stmts:
        if s[0] == "line":
            out.append(pad + s[1])
        elif s[0] == "while":
            out.append("%swhile %s:" % (pad, s[1]))
            out.extend(_render(s[2], depth + 1))
        else:
            _, cond, body, orelse = s
            out.append("%sif %s:" % (pad, cond))
            out.extend(_render(body, depth + 1))
            if orelse and body and body[-1] in (("line", "break"), ("line", "raise SystemExit")):
                out.extend(_render(orelse, depth))  # po break není potřeba else
                continue
            while len(orelse) == 1 and orelse[0][0] == "if":  # else: if  ->  elif
                _, cond, body, orelse = orelse[0]
                out.append("%selif %s:" % (pad, cond))
                out.extend(_render(body, depth + 1))
            if orelse:
                out.append(pad + "else:")
                out.extend(_render(orelse, depth + 1))
    return out


def generate(diagram, title="Program vytvořený z vývojového diagramu"):
    """Vrací (kód, seznam_problémových_bloků). Může vyvolat DiagramError nebo NotStructured."""
    g = _Graph(diagram)
    b = _Builder(g)
    body, _end = b.seq(g.start, set())
    lines = ['"""%s."""' % title, ""] + _render(body)
    code = "\n".join(lines) + "\n"
    if not b.problems and not _valid(code):
        raise NotStructured("výsledný kód není platný Python")
    return code, sorted(set(b.problems))


def describe(diagram):
    """Textový popis diagramu pro AI (číslované bloky a přechody)."""
    nodes = {n["id"]: n for n in diagram.get("nodes", [])}
    order = sorted(nodes, key=lambda i: (nodes[i].get("y", 0), nodes[i].get("x", 0)))
    num = {nid: i + 1 for i, nid in enumerate(order)}
    out_edges = {}
    for e in diagram.get("edges", []):
        if e["src"] in nodes and e["dst"] in nodes:
            out_edges.setdefault(e["src"], []).append(e)
    lines = []
    for nid in order:
        n = nodes[nid]
        text = " ".join((n.get("text") or "").split())
        name = TYPE_NAMES[n["type"]]
        head = "[%d] %s" % (num[nid], name) + (": %s" % text if text and n["type"] not in ("start", "end") else "")
        edges = out_edges.get(nid, [])
        if n["type"] == "decision":
            parts = ["%s -> [%d]" % ((e.get("label") or "?").upper(), num[e["dst"]]) for e in edges]
            head += "  |  " + ", ".join(parts)
        elif edges:
            head += "  -> [%d]" % num[edges[0]["dst"]]
        lines.append(head)
    kinds = {"int": "celá čísla (int)", "float": "desetinná čísla (float)", "str": "text (str)"}
    lines.append("Vstupy načítej jako: %s." % kinds.get(diagram.get("input_type", "int")))
    return "\n".join(lines)
