# aws-iam-rotate

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/chicks-net/aws-iam-rotate/badge)](https://scorecard.dev/viewer/?uri=github.com/chicks-net/aws-iam-rotate)
[![codecov](https://codecov.io/gh/chicks-net/aws-iam-rotate/graph/badge.svg)](https://codecov.io/gh/chicks-net/aws-iam-rotate)
[![Open Source Love png2](https://badges.frapsoft.com/os/v2/open-source.png?v=103)](https://github.com/ellerbrock/open-source-badges/)
[![GPLv2 license](https://img.shields.io/badge/License-GPLv2-blue.svg)](https://github.com/chicks-net/aws-iam-rotate/blob/master/LICENSE)
[![Maintenance](https://img.shields.io/badge/Maintained%3F-yes-green.svg)](https://github.com/chicks-net/aws-iam-rotate/graphs/commit-activity)

This tool replaces the
[AWS](https://aws.amazon.com/) [IAM](https://aws.amazon.com/iam/)
key in your `~/.aws/credentials` with a fresh key.

<!-- It won't replace your existing IAM key until it verifies
that the new key works. -->

## Installation

1. You need [uv](https://docs.astral.sh/uv/) installed.
1. Do `uv sync` to get the venv created. uv will fetch the right Python
   for you if you don't already have it.
1. Use the wrapper script `rotate-iam` to take care of invoking uv
   and rotating your IAM key.

## Usage

```bash
./rotate-iam
```

It respects your `AWS_PROFILE` [environment variable](https://en.wikipedia.org/wiki/Environment_variable)
to find which key to update.

```bash
AWS_PROFILE=foo ./rotate-iam
```

## Testing

The tests use [moto](https://github.com/getmoto/moto) to fake IAM, so they
never touch real AWS or your real `~/.aws/credentials`.

```bash
uv sync
uv run pytest --cov=rotate_iam --cov-branch
```

## Plans

- validate keypair before writing to disk
- deactivate old key
- issue template
