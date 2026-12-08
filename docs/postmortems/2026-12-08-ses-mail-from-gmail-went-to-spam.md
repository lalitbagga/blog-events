# Confirmation email sent "from" a Gmail address landed in spam

**Date:** 2026-12-07/08 · **Impact:** none (test mail to myself)

## What happened
The first confirmation emails were sent through Amazon SES with a Gmail address as the From address. They arrived in the spam folder.

## Cause
Gmail's DMARC policy says only Google's own servers may send mail as `@gmail.com`. SES is not Google, so receivers treat the message as spoofed.

## Fix
Verified my own domain in SES (three DKIM CNAME records, set to DNS-only in Cloudflare) and sent from `blog@lalitbagga.com`. The message now lands in the inbox. Re-tested signup, confirm and unsubscribe on production.

## What I learned
Send from a domain you control and sign. Never use a free-mail address as the From.

## Still open
The SES account is in the sandbox, so only verified recipients can get mail. Production access has to be requested before real subscribers can sign up.
