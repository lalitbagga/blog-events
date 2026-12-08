# Cold starts of 5-8 s at 128 MB made the blog's call time out

**Date:** 2026-12-07 · **Impact:** found in a live test, before any subscriber used the form

## What happened
The first live signup on the production blog failed. The blog waited 5 s for the subscribe API, but the subscribe Lambda needed about 7.5 s on a cold start. The notify Lambda's first cold start was about 7 s.

## Cause
At 128 MB a Lambda gets a small slice of CPU, and importing boto3 is slow on it. The first request after idle pays that cost. My 5 s client timeout was shorter than the cold start.

## Fix
- Subscribe Lambda raised to 512 MB with a 15 s timeout.
- The blog's request timeout raised to 15 s (API Gateway itself gives up at 30 s).
- Ingest and notify are still 128 MB / 10 s. Their `Errors` alarms are the safety net, and raising memory is an optional fix.

## What I learned
Measure cold starts before choosing timeouts, and make the caller's timeout longer than the callee's worst case.
