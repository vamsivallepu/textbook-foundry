# AWS Development Environment

The development AWS resources live in `ap-south-1`:

- S3 bucket: `textbook-foundry-261513860644-ap-south-1`
- RDS identifier: `textbook-foundry-dev`
- RDS security group: `sg-008f30f1337821dd3`
- Database credentials: RDS-managed AWS Secrets Manager secret

The bucket blocks all public access, uses SSE-S3 encryption, has versioning enabled, and expires
old noncurrent versions. The RDS instance is an encrypted, single-AZ PostgreSQL 16
`db.t4g.micro` intended only for development.

RDS, Secrets Manager, S3 storage, requests, backups, and data transfer can incur AWS charges
until the resources are deleted.

## Configuration

Use the AWS CLI default credential chain. Never put AWS access keys or the database password in
the repository.

```dotenv
PIPELINE_DATABASE_SECRET_ARN=<RDS managed secret ARN>
PIPELINE_DATABASE_SECRET_REGION=ap-south-1
PIPELINE_DATABASE_HOST=<RDS endpoint hostname>
PIPELINE_DATABASE_PORT=5432
PIPELINE_DATABASE_NAME=textbook
PIPELINE_AUTO_CREATE_SCHEMA=false
PIPELINE_OBJECT_STORE_BACKEND=s3
PIPELINE_S3_BUCKET=textbook-foundry-261513860644-ap-south-1
PIPELINE_S3_REGION=ap-south-1
```

Apply migrations before starting the API or workers:

```bash
uv run alembic upgrade head
uv run alembic current
```

Run an S3/RDS-backed extraction:

```bash
uv run textbook-pipeline /absolute/path/to/textbook.pdf --engine marker
```

## Network Access

The development RDS instance is publicly addressable because the current GPU workspace is
outside the AWS VPC. Its security group allows PostgreSQL only from the workspace's current
public IPv4 `/32`. If the workspace egress IP changes, replace that rule before reconnecting.

Production should run API and workers inside private VPC subnets, make RDS non-public, and grant
S3 and Secrets Manager access through an IAM role. Do not use AWS root-user access keys for
application workloads.

## Teardown

These resources incur charges until removed. Preserve required data before deletion:

```bash
aws rds delete-db-instance \
  --region ap-south-1 \
  --db-instance-identifier textbook-foundry-dev \
  --skip-final-snapshot

uv run python - <<'PY'
import boto3

boto3.resource("s3", region_name="ap-south-1").Bucket(
    "textbook-foundry-261513860644-ap-south-1"
).object_versions.delete()
PY

aws s3api delete-bucket \
  --region ap-south-1 \
  --bucket textbook-foundry-261513860644-ap-south-1
```

Delete the security group only after RDS deletion completes.
