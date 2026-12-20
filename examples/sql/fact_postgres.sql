WITH RECURSIVE s(pc, n, cs, m, ml, o, r0, r1, r2, r3, r4, r5) AS (
SELECT (0)::int8,
(0)::int8,
ARRAY[-1]::int8[],
('\x00'::bytea)::bytea,
(1)::int8,
('\x'::bytea)::bytea,
(20)::int8,
(0)::int8,
(0)::int8,
(0)::int8,
(0)::int8,
(0)::int8
UNION ALL
SELECT CAST(CASE WHEN pc < 2 THEN CASE WHEN pc < 1 THEN 1::int8 ELSE CASE WHEN (NOT (r0 <= 1::int8)) THEN 3::int8 ELSE (cs)[cardinality(cs) - 0] END END ELSE CASE WHEN pc < 3 THEN ((cs)[1:cardinality(cs) - 1])[cardinality((cs)[1:cardinality(cs) - 1]) - 0] ELSE CASE WHEN pc < 4 THEN 1::int8 ELSE ((cs)[1:cardinality(cs) - 2])[cardinality((cs)[1:cardinality(cs) - 2]) - 0] END END END AS BIGINT),
n + 1,
CASE WHEN pc < 3 THEN CASE WHEN pc < 2 THEN CASE WHEN pc = 0 THEN (cs || ARRAY[2]::int8[]) ELSE cs END ELSE (cs)[1:cardinality(cs) - 1] END ELSE CASE WHEN pc < 4 THEN (cs || ARRAY[r0, 4]::int8[]) ELSE (cs)[1:cardinality(cs) - 2] END END,
m,
CAST(ml AS BIGINT),
o,
CAST(CASE WHEN pc < 3 THEN CASE WHEN pc = 1 THEN CASE WHEN (NOT (r0 <= 1::int8)) THEN r0 ELSE 1::int8 END ELSE r0 END ELSE CASE WHEN pc < 4 THEN ((((r0 >> 32) - (1::int8 >> 32) + (((r0 & 4294967295) - (1::int8 & 4294967295)) >> 32)) << 32) | (((r0 & 4294967295) - (1::int8 & 4294967295)) & 4294967295)) ELSE ((((((cs)[cardinality(cs) - 1])::numeric * r0) % 18446744073709551616) + 27670116110564327424) % 18446744073709551616 - 9223372036854775808)::int8 END END AS BIGINT),
CAST(r1 AS BIGINT),
CAST(r2 AS BIGINT),
CAST(r3 AS BIGINT),
CAST(r4 AS BIGINT),
CAST(r5 AS BIGINT)
FROM s WHERE pc >= 0
)
SELECT r0 AS result FROM s WHERE pc < 0;
