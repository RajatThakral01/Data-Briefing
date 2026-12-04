"""Check the SQL Claude wrote before it runs.

The DuckDB sandbox already has no file or network access; this is the second
layer, and the one that explains problems in plain words so Claude can fix
its query:

- one read-only SELECT over the table "data" (CTEs and UNION allowed);
- only well-known functions; no table functions (read_csv, glob, ...);
- private columns (salary, sick leave) only as the direct argument of
  AVG/SUM/COUNT/MEDIAN (no CASE or FILTER that could narrow it to one person) or
  in a WHERE filter, never listed, never through a whole-row reference, and the
  query must return COUNT(*) so groups of fewer than ten rows can be removed;
- no functions that can build huge values (series, repeat, padding);
- at most 200 rows.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from app.ask.dataset import TABLE
from app.errors import AppError

MAX_ROWS = 200

# DuckDB functions sqlglot doesn't model as its own expression type.
_ALLOWED_ANONYMOUS = {
    "median", "mode", "quantile_cont", "quantile_disc", "percentile_cont", "percentile_disc",
    "date_part", "datepart", "date_diff", "datediff", "date_sub", "date_add", "strptime", "strftime",
    "dayname", "monthname", "yearweek", "week", "weekofyear", "isodow", "dayofweek", "dayofyear",
    "quarter", "year", "month", "day", "epoch", "make_date", "last_day", "time_bucket", "age",
    "nullif", "coalesce", "ifnull", "greatest", "least", "round", "floor", "ceil", "ceiling", "abs",
    "sqrt", "ln", "log", "log10", "exp", "power", "pow", "sign", "trunc", "mod",
    "lower", "upper", "trim", "ltrim", "rtrim", "length", "concat", "replace", "contains",
    "starts_with", "ends_with", "regexp_matches", "split_part", "left", "right", "substring", "substr",
    "strpos", "position", "initcap", "try_cast",
    "string_agg", "count_if", "bool_or", "bool_and", "arg_max", "arg_min", "max_by", "min_by",
    "stddev", "stddev_samp", "stddev_pop", "variance", "var_samp", "corr", "approx_count_distinct",
    "first", "last", "any_value", "row_number", "rank", "dense_rank", "lag", "lead", "ntile",
    "cume_dist", "percent_rank", "isnan", "isinf", "to_timestamp", "date_trunc",
}  # fmt: skip
_BLOCKED_WORDS = ("read", "scan", "file", "glob", "setting", "getenv", "env", "pragma", "extension", "secret")
# Functions that build values of any size from a small input (a billion-row series, a gigabyte string):
# the memory limit does not bound them, so a single question could take the server down.
_BLOCKED_FUNCTIONS = {
    "generate_series", "range", "repeat", "pad", "lpad", "rpad", "space", "explode", "unnest",
    "array", "list_value", "posexplode", "explode_outer", "sequence", "format", "printf",
}  # fmt: skip
_PRIVATE_AGGREGATES = (exp.Avg, exp.Sum, exp.Count)
_PRIVATE_ANON_AGGREGATES = {
    "median",
    "quantile_cont",
    "quantile_disc",
    "percentile_cont",
    "approx_count_distinct",
}


class Rejected(AppError):
    def __init__(self, reason: str) -> None:
        super().__init__("query_rejected", reason, 400)
        self.reason = reason


@dataclass
class CheckedQuery:
    sql: str
    uses_private: bool
    count_column: str | None  # output column holding COUNT(*) when private columns are used


def _function_name(node: exp.Func) -> str:
    return (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()


def _check_functions(tree: exp.Expression) -> None:
    for node in tree.find_all(exp.Func):
        name = _function_name(node)
        if name in _BLOCKED_FUNCTIONS:
            raise Rejected(f"The function {name}() is not allowed here.")
        if isinstance(node, exp.Anonymous):
            if name not in _ALLOWED_ANONYMOUS:
                raise Rejected(f"The function {name}() is not allowed here.")
        elif any(word in name for word in _BLOCKED_WORDS):
            raise Rejected(f"The function {name}() is not allowed here.")


def _check_tables(tree: exp.Expression) -> None:
    ctes = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise Rejected('Only the table "data" can be queried; table functions are not allowed.')
        name = table.name.lower()
        if table.args.get("db") or table.args.get("catalog") or name not in ctes | {TABLE}:
            raise Rejected(f'Only the table "data" can be queried, not "{table.sql()}".')


def _is_private_aggregate(node: exp.Expression) -> bool:
    if isinstance(node, _PRIVATE_AGGREGATES):
        return True
    return isinstance(node, exp.Func) and _function_name(node) in _PRIVATE_ANON_AGGREGATES


def _inside_allowed_aggregate(node: exp.Expression) -> bool:
    """A private column may be aggregated as it is, AVG(salary), or used to filter rows. Anything that
    narrows the aggregate to some rows (CASE, FILTER, multiplying by a condition) could single out one
    person, so the column must be the aggregate's direct argument."""
    parent = node.parent
    if parent is not None and isinstance(parent, exp.Distinct):  # COUNT(DISTINCT salary)
        parent = parent.parent
    if parent is not None and _is_private_aggregate(parent):
        # AVG(salary) OVER (...) gives every row a value; FILTER narrows the rows it covers.
        return not isinstance(parent.parent, exp.Window | exp.Filter)
    while parent is not None and not isinstance(parent, exp.Select):
        if isinstance(parent, exp.Where):
            return True
        if _is_private_aggregate(parent):
            return False  # aggregated, but through an expression
        parent = parent.parent
    return False


def _row_names(tree: exp.Expression) -> set[str]:
    """Names that stand for a whole row (the table, its aliases, CTEs, subqueries)."""
    names = {TABLE}
    for node in tree.find_all(exp.Table, exp.Subquery, exp.CTE):
        if node.alias_or_name:
            names.add(node.alias_or_name.lower())
    return names


def _check_whole_rows(tree: exp.Expression, private: set[str]) -> None:
    """SELECT data FROM data returns each row as one value, private columns included; so does data.*."""
    if not private:
        return
    names = _row_names(tree) - {p.lower() for p in private}
    for column in tree.find_all(exp.Column):
        if isinstance(column.this, exp.Star) or (not column.table and column.name.lower() in names):
            raise Rejected(
                "Name the columns you need: whole rows can't be returned, because some columns are private."
            )


def _check_private(tree: exp.Expression, private: set[str]) -> str | None:
    lowered = {p.lower() for p in private}
    used = [c for c in tree.find_all(exp.Column) if c.name.lower() in lowered]
    if not used:
        return None
    if any(
        isinstance(star, exp.Star)
        for star in tree.find_all(exp.Star)
        if not isinstance(star.parent, exp.Count)
    ):
        raise Rejected(
            "SELECT * is not allowed on this data, because some columns are private. Name the columns."
        )
    for column in used:
        if not _inside_allowed_aggregate(column):
            raise Rejected(
                f'"{column.name}" is private: it can only be used inside AVG, SUM, COUNT or MEDIAN '
                "(or to filter rows), never listed row by row."
            )
    # COUNT(*) must count real rows of "data": no CTEs, subqueries or joins that could repeat them.
    if not isinstance(tree, exp.Select) or any(tree.find_all(exp.CTE, exp.Subquery, exp.Join)):
        raise Rejected(
            "Queries on private columns must be one simple SELECT over the table, "
            "without WITH, joins or subqueries."
        )
    for i, projection in enumerate(tree.expressions):
        inner = projection.this if isinstance(projection, exp.Alias) else projection
        if isinstance(inner, exp.Count) and isinstance(inner.this, exp.Star):
            if not isinstance(projection, exp.Alias):
                projection = exp.alias_(inner, "row_count")
                tree.expressions[i] = projection
                projection.parent = tree
            return projection.alias_or_name
    raise Rejected("Queries that use private columns must also return COUNT(*) for each group.")


def _check_star(tree: exp.Expression, private: set[str]) -> None:
    if private and any(isinstance(s.parent, exp.Select) for s in tree.find_all(exp.Star)):
        raise Rejected(
            "SELECT * is not allowed on this data, because some columns are private. Name the columns."
        )


def check(sql: str, *, private: set[str]) -> CheckedQuery:
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise Rejected("The query is empty.")
    try:
        statements = [s for s in sqlglot.parse(text, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise Rejected(f"The query could not be read: {str(exc).splitlines()[0][:200]}") from None
    if len(statements) != 1:
        raise Rejected("Write exactly one query.")
    tree = statements[0]
    if not isinstance(tree, exp.Select | exp.SetOperation):
        raise Rejected("Only SELECT queries are allowed; nothing can be changed.")
    _check_tables(tree)
    _check_functions(tree)
    _check_star(tree, private)
    _check_whole_rows(tree, private)
    count_column = _check_private(tree, private)

    if isinstance(tree, exp.Select):
        limit = tree.args.get("limit")
        value = limit.expression if limit is not None else None
        if not (isinstance(value, exp.Literal) and value.is_int and int(value.this) <= MAX_ROWS):
            tree = tree.limit(MAX_ROWS)
        out = tree.sql(dialect="duckdb")
    else:
        out = f"SELECT * FROM ({tree.sql(dialect='duckdb')}) AS result LIMIT {MAX_ROWS}"
    return CheckedQuery(sql=out, uses_private=count_column is not None, count_column=count_column)
