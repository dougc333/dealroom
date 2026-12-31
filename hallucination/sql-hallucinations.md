# SQL hallucinations in dealroom

The filename bug has a twin in SQL. The agent guesses a table, a column or a value. Sometimes it gets an error. Sometimes it gets a wrong answer that looks right.

Checked on December 31, 2026, at commit `c5010b9`, on `qoe-data-request-response.xlsx`. Amounts are in $000s.

| What the agent gets wrong | What it sees | Risk |
|---|---|---|
| Table or column doesn't exist | An error with the real names | Low: it can correct itself |
| Column doesn't exist, name in double quotes | **0, no error** | **High** |
| Value doesn't exist | **0 rows, no error** | High |
| Sums a sheet that has total rows | **A number that is too big** | High |
| Result longer than the limit | The first rows, with no sign that more exist | Medium |

To see each one, run `python3 hallucination/show_sql_bugs.py`. The list of all hallucinations is in issue #58.

## Who is affected

`dealroom_harness` and `harness` both use `query_sql()` in `tools/xlsx_tools.py`. `multiagent` has no SQL.

## 1. An invented column returns 0

```sql
SELECT SUM("Total Add-Backs") AS total FROM ebitda_bridge_adjustments
-- total: 0.0        the real answer is 5,400
```

There is no such column. Written as `Total_Add_Backs` or `[Total Add-Backs]` it gives an error. In double quotes it runs.

**Why:** when SQLite finds no column with a double-quoted name, it treats the words as plain text. The sum of text is 0. Comparisons go wrong too: `COUNT(*) ... WHERE "Adjustment Total" > 0` counted all 11 rows.

The same happens through `harness`: `SUM("Total Fees Approved")` on file 626 of media-recap returned 0.0.

**Seen in a real run?** Not in the SQL recorded in `runs/`.

### The source

`tools/xlsx_tools.py`, `query_sql()`, from line 344:

```python
    conn.execute("PRAGMA query_only = ON")
    stop_at = time.monotonic() + 20
    conn.set_progress_handler(lambda: time.monotonic() > stop_at, 100_000)
    try:
        cur = conn.execute(cleaned_sql)                  # an invented "name" passes here
        ...
    except sqlite3.OperationalError as exc:              # so this helpful error is never reached
        conn.close()
        raise sqlite3.OperationalError(
            f"{exc}. Available tables & columns: ..."
        ) from exc
```

### The fix

```python
    conn.execute("PRAGMA query_only = ON")
    conn.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)   # an unknown "name" is an error, not text
```

Tested in this function: the query above then gives `no such column` with the real columns, quoted names that do exist still work, and the existing SQL tests pass. It needs Python 3.12. On an older Python, check the quoted names against the real ones before running the query.

## 2. An invented value returns nothing

A real run, `runs/run-20261222-060523-be0f`:

| Try | Query | Result |
|---|---|---|
| 1 | `[Adjustment Category] = 'Add-Backs'` | Error: no such column, with the real ones |
| 2 | `adjustment_category = 'Add-Backs'` | **0 rows, no error** |
| 3 | `SELECT DISTINCT adjustment_category` | 11 real values |

It did not end well. The agent did step 3, but then wrote that the *earlier finding* had used "Add-Backs" as a category, and listed that as its first critical gap. The earlier findings only say "EBITDA Add-Backs" in their titles. The category was the agent's own invention.

![Trace steps 9 to 14, with row_count 0](traces/trace-sql-zero-rows.png)

In the same summary (`traj-20261222-061636-4ba04e`, line 14) it says it cross-checked `customer-contract-summary.xlsx`, confirmed something via `environmental-permit-schedule.docx` and verified `insurance-program-summary.docx`. The trace has three tool calls, all SQL on `qoe-data-request-response.xlsx`. It opened none of those files.

![The final summary, with the checks it claims](traces/trace-claimed-checks.png)

Its own thinking, just before that answer, says those files still need to be checked.

![The thinking before the final summary](traces/trace-knew-it-had-not-checked.png)

Another run went further (`traj-20261222-103408-fd7ed1`, line 10). The agent made one tool call, a folder listing. Its report shows three SQL queries with results. None of them ran. The amounts come from its task text.

| Query in the report | Result it reported | When run for real |
|---|---|---|
| Unreserved antitrust exposure | $398,000,000 | Empty |
| EBITDA overstatement | $340,000,000 | Error, no such table |
| Advisor fee overstatement | $27.5M | All zeros |

![The report with invented query results](traces/trace-invented-sql-results.png)

The model in these runs was `Qwen/Qwen3-32B-AWQ`.

**Proposed:** compare the files a report says it checked with the files the agent opened.

**Proposed:** when a query with a filter returns 0 rows, add the real values of the filtered column to the result.

## 3. A real column adds up wrong

```sql
SELECT SUM(fy2024_ttm_9_30_24) FROM ebitda_bridge_adjustments
-- 53,018.7        the add-backs are 5,400
```

| Rows in the sum | Amount |
|---|---|
| Reported EBITDA | 18,400 |
| The five add-backs | 5,400 |
| Total Management Adjustments | 5,400, counted again |
| Management Adjusted EBITDA | 23,800 |
| Adjusted EBITDA Margin, "18.7%" | 18.7, read as a number |

`_sql_value()` leaves "18.7%" as text on purpose, but SQLite's `SUM` still reads the 18.7 at the start of it.

**Proposed:** warn when a summed sheet has rows that start with "Total" or hold percentages.

## 4. A long result is cut off without a word

`row_count` is the number of rows *returned*, not the number that match. A query for 11 rows with `max_rows=2` says `row_count: 2`. `harness` uses a limit of 60.

**Proposed:** fetch one row more than the limit, and add `"more": true`.

## What the saved runs show

SQL errors found in `runs/`, by message. Copies of the same run are counted more than once.

| Message | Times |
|---|---|
| no such table: Transaction Expense Add-Back Schedule by Advisor | 4 |
| no such column: Adjustment Category | 3 |
| no such table: EBITDA Bridge & Adjustments | 3 |
| no such column: Taxonomy Code | 1 |
| no such column: Q2 2023 | 1 |
| no such table: exposure_and_reserves | 1 |

"EBITDA Bridge & Adjustments" was not invented. It is the real sheet name, and `query_sql` has accepted sheet names since PR #13.

## Rules to test for

1. A name that doesn't exist is always an error, however it is quoted.
2. A 0 or an empty result says why it is empty.
3. A sum says when it includes total or percentage rows.
4. A cut-off result says so.
