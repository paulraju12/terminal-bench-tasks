Our web servers write nginx-style access logs, rotated into `/app/logs/`. On-call engineers need an hourly latency report, and the old script is gone. Write `/app/report.py` so that

```
python3 /app/report.py <log_dir> <output_csv>
```

reads every access log in `<log_dir>` and writes an hourly summary CSV to `<output_csv>`. Use only the Python standard library. It will also be run on other log directories, so do not hard-code anything about the data in `/app/logs/`. Do not modify `/app/logs/`.

**Which files to read.** Only files whose name is exactly `access.log`, `access.log.N`, or `access.log.N.gz` (N is one or more digits). `.gz` files are gzip-compressed. Ignore every other file in the directory. Lines end in `\n` or `\r\n`.

**Line format.** A valid line looks exactly like this (single spaces, nothing before or after):

```
10.0.3.7 - - [29/Mar/2026:01:15:09 +0530] "GET /api/orders HTTP/1.1" 200 5123 rt=0.042
```

- client: any run of non-space characters (IPv4 or IPv6)
- timestamp: `DD/Mon/YYYY:HH:MM:SS ±HHMM`, local time with its UTC offset; `Mon` is an English three-letter month (`Jan` … `Dec`)
- request: `"METHOD PATH HTTP/1.0"` or `HTTP/1.1`, METHOD is uppercase letters, PATH has no spaces
- status: exactly three digits; size: digits or `-`
- `rt=` is the response time in seconds with exactly three decimals (e.g. `rt=1.204`), or `rt=-` when it was not recorded

Skip any line that doesn't match this format, or whose date/time is not a real calendar date and time (e.g. `30/Feb`, hour `24`), or whose offset hours exceed 14 or offset minutes exceed 59.

**Output.** Group valid lines by the UTC hour they happened in. Write a CSV with exactly this header and one row per hour that has at least one valid line, sorted by hour ascending:

```
hour_utc,requests,unique_ips,p95_ms,errors_5xx
```

- `hour_utc`: e.g. `2026-03-28T19:00Z`
- `requests`: number of valid lines in that hour (including lines with `rt=-`)
- `unique_ips`: number of distinct client strings in that hour
- `p95_ms`: 95th percentile of the response times in that hour, in whole milliseconds, using the nearest-rank method (sort ascending, take the value at 1-based position `ceil(0.95 × n)`). Lines with `rt=-` are excluded from this calculation. If the hour has no recorded response times, leave the field empty.
- `errors_5xx`: number of valid lines with a status from 500 to 599

Use `\n` line endings and no quoting, spaces or extra columns.
