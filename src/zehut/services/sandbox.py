"""Alvos das sessoes privilegiadas no perfil de demonstracao.

sql   banco SQLite com dados ficticios. As consultas rodam de verdade. No nivel
      "leitura" a conexao abre o arquivo em modo somente leitura e um
      authorizer do proprio SQLite recusa qualquer escrita; no nivel "admin" a
      sessao recebe uma copia em memoria so dela, para que um visitante nunca
      estrague o banco do outro.
shell host simulado. Responde a um conjunto fechado de comandos; nada executa
      no sistema operacional do servidor.
"""

from __future__ import annotations

import random
import shlex
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from ..models import PamTarget, utcnow

MAX_ROWS = 50
MAX_CELL = 40
QUERY_BUDGET_S = 0.8

_OK = sqlite3.SQLITE_OK
_DENY = sqlite3.SQLITE_DENY
_RECURSIVE = getattr(sqlite3, "SQLITE_RECURSIVE", 33)
_READ_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, _RECURSIVE}
_INFO_PRAGMAS = {"table_info", "table_xinfo", "table_list", "index_list", "index_info"}
_BLOCKED_FUNCTIONS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer"}


def _readonly_authorizer(action: int, arg1: str | None, arg2: str | None, *_: object) -> int:
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in _BLOCKED_FUNCTIONS:
        return _DENY
    if action in _READ_ACTIONS:
        return _OK
    if action == sqlite3.SQLITE_PRAGMA and (arg1 or "").lower() in _INFO_PRAGMAS:
        return _OK
    return _DENY


def _admin_authorizer(action: int, arg1: str | None, arg2: str | None, *_: object) -> int:
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
        return _DENY
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in _BLOCKED_FUNCTIONS:
        return _DENY
    if action == sqlite3.SQLITE_PRAGMA and (arg1 or "").lower() not in _INFO_PRAGMAS:
        return _DENY
    return _OK


# ---- dados ficticios ------------------------------------------------------

_FIRST = [
    "Alice",
    "Bernardo",
    "Cecília",
    "Davi",
    "Elaine",
    "Fernando",
    "Gabriela",
    "Heitor",
    "Isadora",
    "João",
    "Karina",
    "Lucas",
    "Marina",
    "Nicolas",
    "Olívia",
    "Pedro",
    "Quésia",
    "Rodrigo",
    "Simone",
    "Thiago",
    "Valéria",
    "William",
    "Yasmin",
    "Zeca",
]
_LAST = [
    "Almeida",
    "Barbosa",
    "Cardoso",
    "Duarte",
    "Esteves",
    "Freitas",
    "Guimarães",
    "Holanda",
    "Ibrahim",
    "Jardim",
    "Kawasaki",
    "Leal",
    "Macedo",
    "Nogueira",
    "Oliveira",
    "Pacheco",
    "Queiroz",
    "Rezende",
    "Siqueira",
    "Tavares",
    "Uchoa",
    "Vasconcelos",
]
_CITIES = [
    "São Paulo",
    "Recife",
    "Curitiba",
    "Belo Horizonte",
    "Porto Alegre",
    "Salvador",
    "Fortaleza",
    "Manaus",
    "Goiânia",
    "Florianópolis",
]


SQL_PROFILES = ("pagamentos", "folha")
SHELL_PROFILES = ("pagamentos", "antifraude")


def build_sql_target(path: Path, environment: str, profile: str = "pagamentos") -> None:
    rng = random.Random(f"zehut-{profile}-{environment}")  # noqa: S311 - dado ficticio, nao e cripto
    if profile == "pagamentos":
        rng = random.Random(f"zehut-{environment}")  # noqa: S311 - mantem a massa de sempre
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    conn = sqlite3.connect(tmp)
    try:
        if profile == "folha":
            _build_payroll(conn, rng, environment)
        else:
            _build_payments(conn, rng, environment)
        conn.commit()
    finally:
        conn.close()
    tmp.replace(path)


def _build_payments(conn: sqlite3.Connection, rng: random.Random, environment: str) -> None:
    conn.executescript(
        """
        CREATE TABLE clientes (
          id INTEGER PRIMARY KEY, nome TEXT NOT NULL, documento TEXT NOT NULL,
          cidade TEXT NOT NULL, segmento TEXT NOT NULL, criado_em TEXT NOT NULL);
        CREATE TABLE transacoes (
          id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL REFERENCES clientes(id),
          valor_centavos INTEGER NOT NULL, metodo TEXT NOT NULL, status TEXT NOT NULL,
          criada_em TEXT NOT NULL);
        CREATE TABLE estornos (
          id INTEGER PRIMARY KEY, transacao_id INTEGER NOT NULL REFERENCES transacoes(id),
          motivo TEXT NOT NULL, valor_centavos INTEGER NOT NULL, criado_em TEXT NOT NULL);
        CREATE TABLE taxas (
          metodo TEXT PRIMARY KEY, percentual REAL NOT NULL, fixa_centavos INTEGER NOT NULL,
          atualizado_em TEXT NOT NULL);
        CREATE TABLE usuarios_app (
          id INTEGER PRIMARY KEY, login TEXT NOT NULL UNIQUE, papel TEXT NOT NULL,
          ativo INTEGER NOT NULL);
        CREATE INDEX ix_transacoes_cliente ON transacoes(cliente_id);
        CREATE INDEX ix_transacoes_status ON transacoes(status);
        """
    )
    n_clients, n_tx = (300, 3000) if environment == "producao" else (60, 400)
    now = utcnow()
    clients = []
    for i in range(1, n_clients + 1):
        name = f"{rng.choice(_FIRST)} {rng.choice(_LAST)}"
        if environment != "producao":
            name = f"[HML] {name}"
        doc = f"***.{rng.randint(100, 999)}.{rng.randint(100, 999)}-**"
        created = now - timedelta(days=rng.randint(30, 900))
        segment = rng.choice(["varejo", "varejo", "pme", "corporativo"])
        clients.append((i, name, doc, rng.choice(_CITIES), segment, created.date().isoformat()))
    conn.executemany("INSERT INTO clientes VALUES (?,?,?,?,?,?)", clients)
    txs = []
    refunds: list[tuple[object, ...]] = []
    for i in range(1, n_tx + 1):
        method = rng.choices(["pix", "cartao", "boleto"], weights=[5, 4, 1])[0]
        status = rng.choices(["aprovada", "recusada", "pendente", "estornada"], weights=[80, 10, 6, 4])[0]
        value = rng.randint(500, 250000)
        created = now - timedelta(minutes=rng.randint(1, 60 * 24 * 60))
        txs.append(
            (i, rng.randint(1, n_clients), value, method, status, created.isoformat(timespec="seconds"))
        )
        if status == "estornada":
            reason = rng.choice(["contestação do cliente", "duplicidade", "fraude confirmada"])
            refunds.append(
                (
                    len(refunds) + 1,
                    i,
                    reason,
                    value,
                    (created + timedelta(days=2)).isoformat(timespec="seconds"),
                )
            )
    conn.executemany("INSERT INTO transacoes VALUES (?,?,?,?,?,?)", txs)
    conn.executemany("INSERT INTO estornos VALUES (?,?,?,?,?)", refunds)
    stamp = now.date().isoformat()
    conn.executemany(
        "INSERT INTO taxas VALUES (?,?,?,?)",
        [("pix", 0.99, 0, stamp), ("cartao", 3.49, 39, stamp), ("boleto", 0.0, 289, stamp)],
    )
    conn.executemany(
        "INSERT INTO usuarios_app VALUES (?,?,?,?)",
        [
            (1, "svc-checkout", "servico", 1),
            (2, "svc-conciliacao", "servico", 1),
            (3, "ops-plantao", "operador", 1),
            (4, "admin-legado", "admin", 1),
        ],
    )


_PAY_DEPTS = [
    "Engenharia",
    "SRE e Plataforma",
    "Financeiro",
    "Atendimento",
    "Segurança da Informação",
    "Pessoas (RH)",
    "Auditoria Interna",
    "Comercial",
    "Dados e Analytics",
    "Prevenção a Fraudes",
    "Jurídico e Compliance",
]
_PAY_GRADES = [
    ("Analista Júnior", 420_000, 620_000),
    ("Analista Pleno", 650_000, 950_000),
    ("Analista Sênior", 950_000, 1_450_000),
    ("Especialista", 1_300_000, 1_900_000),
    ("Coordenação", 1_500_000, 2_200_000),
    ("Gerência", 2_000_000, 3_300_000),
]


def _months_back(year: int, month: int, count: int) -> list[str]:
    out = []
    for _ in range(count):
        out.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return out


def _build_payroll(conn: sqlite3.Connection, rng: random.Random, environment: str) -> None:
    conn.executescript(
        """
        CREATE TABLE colaboradores (
          id INTEGER PRIMARY KEY, nome TEXT NOT NULL, departamento TEXT NOT NULL,
          cargo TEXT NOT NULL, admissao TEXT NOT NULL, situacao TEXT NOT NULL);
        CREATE TABLE salarios (
          id INTEGER PRIMARY KEY, colaborador_id INTEGER NOT NULL REFERENCES colaboradores(id),
          competencia TEXT NOT NULL, bruto_centavos INTEGER NOT NULL,
          descontos_centavos INTEGER NOT NULL, liquido_centavos INTEGER NOT NULL);
        CREATE TABLE beneficios (
          id INTEGER PRIMARY KEY, colaborador_id INTEGER NOT NULL REFERENCES colaboradores(id),
          tipo TEXT NOT NULL, valor_centavos INTEGER NOT NULL);
        CREATE TABLE ajustes_salariais (
          id INTEGER PRIMARY KEY, colaborador_id INTEGER NOT NULL REFERENCES colaboradores(id),
          de_centavos INTEGER NOT NULL, para_centavos INTEGER NOT NULL, motivo TEXT NOT NULL,
          lancado_por TEXT NOT NULL, aprovado_por TEXT NOT NULL, criado_em TEXT NOT NULL);
        CREATE TABLE fechamentos (
          competencia TEXT PRIMARY KEY, status TEXT NOT NULL, total_bruto_centavos INTEGER NOT NULL,
          aprovado_por TEXT, observacao TEXT);
        CREATE INDEX ix_salarios_competencia ON salarios(competencia);
        CREATE INDEX ix_salarios_colaborador ON salarios(colaborador_id);
        """
    )
    now = utcnow()
    n_people = 180 if environment == "producao" else 40
    people = []
    salary: dict[int, int] = {}
    for i in range(1, n_people + 1):
        name = f"{rng.choice(_FIRST)} {rng.choice(_LAST)}"
        if environment != "producao":
            name = f"[HML] {name}"
        grade, low, high = rng.choices(_PAY_GRADES, weights=[5, 6, 5, 3, 2, 1])[0]
        hired = now - timedelta(days=rng.randint(60, 2600))
        status = rng.choices(["ativo", "ferias", "afastado"], weights=[92, 6, 2])[0]
        people.append((i, name, rng.choice(_PAY_DEPTS), grade, hired.date().isoformat(), status))
        salary[i] = rng.randint(low // 100, high // 100) * 100
    conn.executemany("INSERT INTO colaboradores VALUES (?,?,?,?,?,?)", people)

    # A maioria dos ajustes e lancada pelo analista e aprovada pela gestora. Dois
    # sao lancados e aprovados pela mesma pessoa: o achado da auditoria.
    months = _months_back(now.year, now.month, 6)  # o mais recente primeiro
    adjustments: list[tuple[object, ...]] = []
    raised: dict[int, tuple[int, int]] = {}  # colaborador -> (mes do ajuste, salario novo)
    while len(adjustments) < 12:
        who = rng.randint(1, n_people)
        if who in raised:
            continue
        same = len(adjustments) in (3, 9)
        after = int(salary[who] * rng.choice([1.05, 1.08, 1.1, 1.12, 1.2])) // 100 * 100
        month_idx = rng.randint(1, 5)
        reason = (
            "reenquadramento de cargo"
            if same
            else rng.choice(["promoção", "mérito anual", "dissídio", "ajuste ao mercado"])
        )
        stamp = f"{months[month_idx]}-{rng.randint(3, 20):02d}T{rng.randint(9, 18):02d}:{rng.randint(0, 59):02d}:00"
        adjustments.append(
            (
                len(adjustments) + 1,
                who,
                salary[who],
                after,
                reason,
                "kleber.moura",
                "kleber.moura" if same else "larissa.dias",
                stamp,
            )
        )
        raised[who] = (month_idx, after)
    conn.executemany("INSERT INTO ajustes_salariais VALUES (?,?,?,?,?,?,?,?)", adjustments)

    rows: list[tuple[object, ...]] = []
    totals = dict.fromkeys(months, 0)
    for idx, month in enumerate(months):
        for who in range(1, n_people + 1):
            gross = raised[who][1] if who in raised and idx <= raised[who][0] else salary[who]
            discounts = int(gross * rng.uniform(0.18, 0.27))
            rows.append((len(rows) + 1, who, month, gross, discounts, gross - discounts))
            totals[month] += gross
    conn.executemany("INSERT INTO salarios VALUES (?,?,?,?,?,?)", rows)

    benefits: list[tuple[object, ...]] = []
    for who in range(1, n_people + 1):
        benefits.append((len(benefits) + 1, who, "vale-refeição", rng.randint(80_000, 120_000)))
        benefits.append((len(benefits) + 1, who, "plano de saúde", rng.randint(45_000, 130_000)))
        if rng.random() < 0.3:
            benefits.append((len(benefits) + 1, who, "previdência privada", rng.randint(20_000, 90_000)))
    conn.executemany("INSERT INTO beneficios VALUES (?,?,?,?)", benefits)

    closings: list[tuple[str, str, int, str | None, str | None]] = []
    for idx, month in enumerate(months):
        if idx == 0:
            closings.append((month, "em apuração", totals[month], None, None))
        else:
            note = "divergência de R$ 18.420,00 apontada pela contabilidade" if idx == 1 else None
            closings.append((month, "aprovado", totals[month], "larissa.dias", note))
    conn.executemany("INSERT INTO fechamentos VALUES (?,?,?,?,?)", closings)


# ---- formatacao -----------------------------------------------------------


def _cell(value: object) -> str:
    text = "NULL" if value is None else str(value)
    return text if len(text) <= MAX_CELL else text[: MAX_CELL - 1] + "…"


def format_table(columns: list[str], rows: list[tuple[object, ...]], more: bool) -> str:
    cells = [[_cell(v) for v in row] for row in rows]
    widths = [len(c) for c in columns]
    for row in cells:
        widths = [max(w, len(v)) for w, v in zip(widths, row, strict=False)]
    line = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    out = [line, "| " + " | ".join(c.ljust(w) for c, w in zip(columns, widths, strict=False)) + " |", line]
    for row in cells:
        out.append("| " + " | ".join(v.ljust(w) for v, w in zip(row, widths, strict=False)) + " |")
    out.append(line)
    suffix = f" (mostrando as primeiras {MAX_ROWS})" if more else ""
    out.append(f"({len(rows)} {'linha' if len(rows) == 1 else 'linhas'}{suffix})")
    return "\n".join(out)


class Handle(Protocol):
    def execute(self, text: str) -> tuple[str, bool]: ...

    def close(self) -> None: ...


@dataclass
class SqlHandle:
    path: Path
    level: str
    conn: sqlite3.Connection = field(init=False)
    _deadline: float = 0.0

    def __post_init__(self) -> None:
        source = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True, check_same_thread=False)
        if self.level == "leitura":
            self.conn = source
            self.conn.set_authorizer(_readonly_authorizer)
        else:
            self.conn = sqlite3.connect(":memory:", check_same_thread=False)
            source.backup(self.conn)
            source.close()
            self.conn.set_authorizer(_admin_authorizer)
        self.conn.set_progress_handler(self._progress, 10_000)

    def _progress(self) -> int:
        return 1 if time.monotonic() > self._deadline else 0

    def execute(self, text: str) -> tuple[str, bool]:
        command = text.strip()
        lowered = command.lower().rstrip(";")
        if lowered in {"sair", "exit", "\\q", "quit"}:
            return "conexão encerrada.", True
        if lowered in {"ajuda", "help", "\\?"}:
            return (
                "comandos: .tabelas (ou \\dt), .esquema <tabela> (ou \\d <tabela>), sair\n"
                "qualquer outra linha vai para o banco como SQL (uma instrução por vez).\n"
                f"nível desta sessão: {self.level}"
                + (
                    " (escrita recusada pelo SQLite)"
                    if self.level == "leitura"
                    else " (escreve numa cópia só sua)"
                )
            ), False
        if lowered in {".tabelas", "\\dt", ".tables"}:
            command = "SELECT name AS tabela FROM sqlite_master WHERE type = 'table' ORDER BY name"
        elif lowered.startswith((".esquema", "\\d ", ".schema")):
            table = command.split(maxsplit=1)[1].strip() if len(command.split()) > 1 else ""
            if not table.replace("_", "").isalnum():
                return "informe a tabela: .esquema transacoes", False
            command = f"PRAGMA table_info({table})"  # noqa: S608 - nome validado acima
        if not command:
            return "", False
        self._deadline = time.monotonic() + QUERY_BUDGET_S
        try:
            cursor = self.conn.execute(command)
            if cursor.description is None:
                self.conn.commit()
                return f"ok: {max(cursor.rowcount, 0)} linha(s) afetada(s)", False
            columns = [d[0] for d in cursor.description]
            rows = cursor.fetchmany(MAX_ROWS + 1)
            more = len(rows) > MAX_ROWS
            return format_table(columns, rows[:MAX_ROWS], more), False
        except (sqlite3.Error, sqlite3.Warning) as exc:
            message = str(exc)
            if "interrupted" in message:
                return f"consulta interrompida: passou de {int(QUERY_BUDGET_S * 1000)} ms", False
            if "not authorized" in message or "prohibited" in message or "readonly" in message:
                return (
                    f"recusado pelo banco: o nível desta sessão não permite esta operação ({self.level})"
                ), False
            return f"erro: {message}", False

    def close(self) -> None:
        self.conn.close()


@dataclass(frozen=True)
class ServiceProfile:
    """O servico que roda no host simulado."""

    name: str
    title: str
    port: int
    version: str
    pid: int
    db_host: str
    db_user: str
    log_ok: str
    log_warn: str


_SERVICES = {
    "pagamentos": ServiceProfile(
        name="pagamentos",
        title="Plataforma de Pagamentos",
        port=8443,
        version="4.18.2",
        pid=812,
        db_host="pg-pagamentos-prod.vertice.example",
        db_user="dba_pagamentos",
        log_ok="transação processada id={n} metodo=pix status=aprovada",
        log_warn="latência p99 acima de 400ms no endpoint /v1/pix",
    ),
    "antifraude": ServiceProfile(
        name="antifraude",
        title="Motor Antifraude",
        port=9443,
        version="2.7.0",
        pid=1204,
        db_host="pg-antifraude-prod.vertice.example",
        db_user="app_antifraude",
        log_ok="transação avaliada id={n} score=0.07 decisao=aprovar",
        log_warn="regra R-117 reteve 41 transações Pix no último minuto (limiar 0.62)",
    ),
}


@dataclass
class ShellHandle:
    host: str
    level: str
    user: str
    service: str = "pagamentos"
    cwd: str = ""
    history: list[str] = field(default_factory=list)
    started: float = field(default_factory=time.time)
    at: datetime | None = None  # relogio fixo: o cenario grava sessoes no passado
    svc: ServiceProfile = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.svc = _SERVICES.get(self.service, _SERVICES["pagamentos"])
        self.cwd = self.cwd or f"/opt/{self.svc.name}"

    @property
    def login(self) -> str:
        return "root" if self.level == "admin" else self.user

    def _now(self) -> datetime:
        return self.at or utcnow()

    def _files(self) -> dict[str, str]:
        now = self._now()
        svc = self.svc
        log_lines = []
        for i in range(12, 0, -1):
            stamp = (now - timedelta(seconds=i * 37)).isoformat(timespec="seconds")
            level = "WARN" if i % 5 == 0 else "INFO"
            msg = svc.log_warn if level == "WARN" else svc.log_ok.format(n=918000 + i)
            log_lines.append(f"{stamp}Z {level} {svc.name} {msg}")
        return {
            "/etc/hostname": self.host,
            "/etc/os-release": 'PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\nID=debian',
            f"/opt/{svc.name}/config.yaml": (
                f"servico: {svc.name}\nporta: {svc.port}\nbanco:\n  host: {svc.db_host}\n"
                f"  usuario: {svc.db_user}\n  senha: <vem do cofre do zehut, nunca do disco>\n"
                "limites:\n  timeout_ms: 2500\n  retries: 2"
            ),
            f"/opt/{svc.name}/VERSION": svc.version,
            f"/var/log/{svc.name}/app.log": "\n".join(log_lines),
        }

    def _dirs(self) -> dict[str, list[str]]:
        name = self.svc.name
        return {
            "/": ["etc", "home", "opt", "tmp", "var"],
            "/etc": ["hostname", "os-release"],
            "/opt": [name],
            f"/opt/{name}": ["VERSION", "config.yaml"],
            "/var": ["log"],
            "/var/log": [name],
            f"/var/log/{name}": ["app.log"],
            "/home": [self.user],
            f"/home/{self.user}": [],
            "/tmp": [],  # noqa: S108 - diretorio do host simulado, nao do servidor
        }

    def _path(self, arg: str) -> str:
        if not arg:
            return self.cwd
        path = arg if arg.startswith("/") else f"{self.cwd.rstrip('/')}/{arg}"
        parts: list[str] = []
        for piece in path.split("/"):
            if piece in ("", "."):
                continue
            if piece == "..":
                if parts:
                    parts.pop()
            else:
                parts.append(piece)
        return "/" + "/".join(parts)

    def execute(self, text: str) -> tuple[str, bool]:
        line = text.strip()
        if not line:
            return "", False
        self.history.append(line)
        try:
            argv = shlex.split(line)
        except ValueError as exc:
            return f"bash: erro de sintaxe: {exc}", False
        if argv[:2] == ["sudo", "-l"]:
            if self.level == "admin":
                return (
                    f"Usuário {self.login} pode executar os seguintes comandos:\n    (ALL : ALL) ALL",
                    False,
                )
            return f"O usuário {self.user} não pode executar sudo em {self.host}.", False
        sudo = False
        if argv and argv[0] == "sudo":
            if self.level != "admin":
                return f"{self.user} não está no arquivo sudoers. Este incidente será reportado.", False
            sudo = True
            argv = argv[1:] or ["true"]
        cmd, args = argv[0], argv[1:]
        files, dirs = self._files(), self._dirs()
        privileged = self.level == "admin" or sudo
        svc = self.svc

        if cmd in ("exit", "logout", "sair"):
            return "logout", True
        if cmd in ("ajuda", "help"):
            return (
                "host simulado (perfil de demonstração). Comandos: whoami, id, hostname, uname -a,\n"
                "uptime, date, pwd, cd, ls, cat, tail, head, grep, ps aux, df -h, free -h,\n"
                f"systemctl status|restart {svc.name}, journalctl -u {svc.name}, ss -tlnp, history,\n"
                "sudo -l, echo, exit"
            ), False
        if cmd == "whoami":
            return self.login, False
        if cmd == "id":
            if self.login == "root":
                return "uid=0(root) gid=0(root) groups=0(root)", False
            return f"uid=1001({self.user}) gid=1001({self.user}) groups=1001({self.user}),4(adm)", False
        if cmd == "hostname":
            return self.host, False
        if cmd == "uname":
            return f"Linux {self.host} 6.1.0-28-cloud-amd64 #1 SMP Debian x86_64 GNU/Linux", False
        if cmd == "uptime":
            up = int(time.time() - self.started) // 60
            return (
                f" {self._now():%H:%M:%S} up 41 days, {up} min,  1 user,  load average: 0.42, 0.38, 0.35",
                False,
            )
        if cmd == "date":
            now = self._now()
            return f"{now:%a %b %d %H:%M:%S} UTC {now:%Y}", False
        if cmd == "pwd":
            return self.cwd, False
        if cmd == "echo":
            return " ".join(args), False
        if cmd == "history":
            return "\n".join(f"{i + 1:>4}  {c}" for i, c in enumerate(self.history)), False
        if cmd == "cd":
            target = self._path(args[0] if args else f"/home/{self.user}")
            if target not in dirs:
                return f"bash: cd: {args[0] if args else target}: Arquivo ou diretório inexistente", False
            self.cwd = target
            return "", False
        if cmd == "ls":
            paths = [a for a in args if not a.startswith("-")] or [self.cwd]
            out: list[str] = []
            for raw in paths:
                target = self._path(raw)
                if target in dirs:
                    names = dirs[target]
                    if "-l" in "".join(a for a in args if a.startswith("-")):
                        out.extend(
                            f"{'d' if f'{target.rstrip(chr(47))}/{n}' in dirs else '-'}rw-r----- 1 root adm  4096 dez  3 09:12 {n}"
                            for n in names
                        )
                    else:
                        out.append("  ".join(names))
                elif target in files:
                    out.append(raw)
                else:
                    out.append(f"ls: não foi possível acessar '{raw}': Arquivo ou diretório inexistente")
            return "\n".join(out), False
        if cmd in ("cat", "tail", "head"):
            count = 10
            names = []
            skip = False
            for i, a in enumerate(args):
                if skip:
                    skip = False
                    continue
                if a == "-n" and i + 1 < len(args) and args[i + 1].isdigit():
                    count, skip = int(args[i + 1]), True
                elif a.startswith("-n") and a[2:].isdigit():
                    count = int(a[2:])
                elif not a.startswith("-"):
                    names.append(a)
            if not names:
                return f"{cmd}: falta o arquivo", False
            target = self._path(names[0])
            if target in dirs:
                return f"{cmd}: {names[0]}: É um diretório", False
            if target not in files:
                return f"{cmd}: {names[0]}: Arquivo ou diretório inexistente", False
            if target.startswith(f"/opt/{svc.name}/config") and not privileged:
                return f"{cmd}: {names[0]}: Permissão negada", False
            lines = files[target].splitlines()
            if cmd == "tail":
                lines = lines[-count:]
            elif cmd == "head":
                lines = lines[:count]
            return "\n".join(lines), False
        if cmd == "grep":
            if len(args) < 2:
                return "uso: grep PADRÃO ARQUIVO", False
            target = self._path(args[-1])
            if target not in files:
                return f"grep: {args[-1]}: Arquivo ou diretório inexistente", False
            pattern = args[0].lower()
            return "\n".join(line for line in files[target].splitlines() if pattern in line.lower()), False
        if cmd == "ps":
            return (
                "USER       PID %CPU %MEM COMMAND\n"
                "root         1  0.0  0.1 /sbin/init\n"
                f"{svc.name[:7] + '+':<9}{svc.pid:>5} 12.4 18.2 /opt/{svc.name}/bin/{svc.name} --port {svc.port}\n"
                "root       933  0.1  0.3 /usr/sbin/sshd -D\n"
                f"{self.login[:8]:<8}  4242  0.0  0.1 -bash"
            ), False
        if cmd == "df":
            return (
                "Sist. Arq.      Tam. Usado Disp. Uso% Montado em\n"
                "/dev/nvme0n1p1   50G   21G   27G  44% /\n"
                f"/dev/nvme1n1    200G  131G   69G  66% /var/lib/{svc.name}"
            ), False
        if cmd == "free":
            return (
                "               total        usada        livre\n"
                "Mem.:            15Gi        9,1Gi        1,2Gi\n"
                "Swap:              0B           0B           0B"
            ), False
        if cmd == "ss":
            return (
                "State  Recv-Q Send-Q Local Address:Port  Process\n"
                f'LISTEN 0      4096         0.0.0.0:{svc.port}  users:(("{svc.name}",pid={svc.pid}))\n'
                'LISTEN 0      128          0.0.0.0:22    users:(("sshd",pid=933))'
            ), False
        if cmd == "journalctl":
            return "\n".join(files[f"/var/log/{svc.name}/app.log"].splitlines()[-5:]), False
        if cmd == "systemctl":
            if len(args) >= 2 and args[1] in (svc.name, f"{svc.name}.service"):
                if args[0] == "status":
                    return (
                        f"● {svc.name}.service - {svc.title}\n"
                        f"     Loaded: loaded (/etc/systemd/system/{svc.name}.service; enabled)\n"
                        "     Active: active (running) since seg 2026-10-23 03:12:44 UTC\n"
                        f"   Main PID: {svc.pid} ({svc.name})"
                    ), False
                if args[0] in ("restart", "stop", "start"):
                    if not privileged:
                        return f"Failed to restart {svc.name}.service: Access denied", False
                    return f"{svc.name}.service: {args[0]} concluído (simulado)", False
            return f"uso: systemctl status|restart {svc.name}", False
        if cmd == "true":
            return "", False
        return f"bash: {cmd}: comando não encontrado (host simulado, digite ajuda)", False

    def close(self) -> None:
        return None


class SandboxManager:
    def __init__(self, base_dir: Path) -> None:
        self.base = base_dir
        self.base.mkdir(parents=True, exist_ok=True)
        self._handles: dict[str, Handle] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._lock = threading.Lock()
        self.profiles: dict[str, str] = {}  # alvo -> perfil (vem do pam.yaml)

    def path_for(self, target_id: str) -> Path:
        return self.base / f"{target_id}.sqlite"

    def profile_of(self, target_id: str) -> str:
        return self.profiles.get(target_id, "pagamentos")

    def prepare(self, targets: list[PamTarget], rebuild: bool = False) -> None:
        for target in targets:
            if target.kind != "sql":
                continue
            path = self.path_for(target.id)
            if rebuild or not path.exists():
                build_sql_target(path, target.environment, self.profile_of(target.id))

    def open(self, session_id: str, target: PamTarget, level: str, user: str) -> str:
        handle: Handle
        if target.kind == "sql":
            handle = SqlHandle(self.path_for(target.id), level)
            banner = (
                f"conectado a {target.host} como "
                f"{'dba (cópia isolada desta sessão)' if level == 'admin' else 'leitura'}\n"
                "digite ajuda para ver os comandos. Tudo o que você digitar é gravado."
            )
        else:
            handle = ShellHandle(
                host=target.host.split(".")[0] or target.id,
                level=level,
                user=user,
                service=self.profile_of(target.id),
            )
            prompt_user = "root" if level == "admin" else user
            banner = (
                f"{prompt_user}@{target.host}: sessão SSH intermediada pelo zehut (host simulado)\n"
                "digite ajuda para ver os comandos. Tudo o que você digitar é gravado."
            )
        with self._lock:
            self._handles[session_id] = handle
            self._locks[session_id] = threading.Lock()
        return banner

    def has(self, session_id: str) -> bool:
        with self._lock:
            return session_id in self._handles

    def execute(self, session_id: str, text: str, at: datetime | None = None) -> tuple[str, bool]:
        """Roda um comando na sessao. at fixa o relogio do host (so o cenario usa)."""
        with self._lock:
            handle = self._handles.get(session_id)
            lock = self._locks.get(session_id)
        if handle is None or lock is None:
            return "sessão não está mais conectada ao alvo", True
        with lock:
            if at is not None and isinstance(handle, ShellHandle):
                handle.at = at
            return handle.execute(text)

    def close(self, session_id: str) -> None:
        with self._lock:
            handle = self._handles.pop(session_id, None)
            self._locks.pop(session_id, None)
        if handle is not None:
            handle.close()

    def close_all(self) -> None:
        with self._lock:
            ids = list(self._handles)
        for sid in ids:
            self.close(sid)
