# Run Locust on AWS

This guide runs the load test on an EC2 load-generator instance instead of
the local machine. It avoids using all local CPU cores and keeps the test
traffic closer to the AWS application.

## 1. Enable the load-generator instance

From the `terraform` directory, edit `terraform.tfvars`:

```hcl
locust_instance_count = 1
locust_instance_type  = "c6i.xlarge"
```

The load-generator instance adds 4 vCPUs. With the example autoscaling
configuration, the peak usage is 60 vCPUs:

```text
3 x c6i.4xlarge = 48
1 x c6i.2xlarge = 8
1 x m6i.large   = 2
1 x c6i.xlarge  = 4
Total           = 62
```

The `vcpu_quota` value must be at least 62.

Apply the change:

```bash
terraform plan
terraform apply
```

The instance is created with:

- Python 3.11
- Locust
- Redis and PyMongo clients
- A `/opt/venv` virtual environment
- The application target URL in `BENCH_TARGET_HOST`
- Redis and MongoDB URLs in `BENCH_REDIS_URL` and `BENCH_MONGO_URI`

Get the load-generator instance ID:

```bash
export AWS_REGION="us-east-1"

aws ec2 describe-instances \
  --region "$AWS_REGION" \
  --filters \
    'Name=tag:Role,Values=loadgen' \
    'Name=instance-state-name,Values=running' \
  --query 'Reservations[].Instances[].InstanceId' \
  --output text
```

If the region is not `us-east-1`, replace it with the region in
`terraform.tfvars`.

Save the instance ID:

```bash
export LOADGEN_INSTANCE_ID="<instance-id-from-the-command-above>"
```

## 2. Permit SSM access

The IAM user that starts the session needs `ssm:StartSession` for the
load-generator instance and `AWS-StartPortForwardingSession` document.

An AWS administrator can attach a policy similar to:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "ssm:StartSession",
      "Resource": [
        "arn:aws:ec2:us-east-1:713054633336:instance/<loadgen-instance-id>",
        "arn:aws:ssm:us-east-1::document/AWS-StartPortForwardingSession"
      ]
    },
    {
      "Effect": "Allow",
      "Action": "ssm:TerminateSession",
      "Resource": "arn:aws:ssm:us-east-1:713054633336:session/${aws:username}-*"
    }
  ]
}
```

The policy also needs the regular shell-session document for interactive
sessions:

```json
"arn:aws:ssm:us-east-1::document/SSM-SessionManagerRunShell"
```

Replace the account ID, region, and instance ID with the values for your
account.

## 3. Create a private S3 handoff

The user CSV contains plaintext passwords, so it must not be committed to
Git or uploaded to a public bucket.

Create a private bucket:

```bash
export USERS_BUCKET="hof-locust-users-$(date +%s)"

aws s3api create-bucket \
  --region us-east-1 \
  --bucket "$USERS_BUCKET"

aws s3api put-public-access-block \
  --region us-east-1 \
  --bucket "$USERS_BUCKET" \
  --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

aws s3api put-bucket-encryption \
  --region us-east-1 \
  --bucket "$USERS_BUCKET" \
  --server-side-encryption-configuration \
    '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
```

Upload the generated CSV:

```bash
cd ../backend

aws s3 cp \
  tests/load_tests/users.csv \
  "s3://$USERS_BUCKET/users.csv"
```

The EC2 role must be able to read this object. Its name is
`<name_prefix>-ec2`, for example `leaderboard-bench-ec2`.

Create an IAM policy file:

```bash
export EC2_ROLE_NAME="leaderboard-bench-ec2"

cat > /tmp/locust-users-read-policy.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "s3:GetObject"
      ],
      "Resource": "arn:aws:s3:::${USERS_BUCKET}/users.csv"
    }
  ]
}
EOF

aws iam put-role-policy \
  --role-name "$EC2_ROLE_NAME" \
  --policy-name LocustUsersRead \
  --policy-document file:///tmp/locust-users-read-policy.json

rm /tmp/locust-users-read-policy.json
```

Replace `leaderboard-bench-ec2` if the Terraform `name_prefix` was changed.

## 4. Open an SSM shell

Install the AWS Session Manager plugin locally before using this command.

```bash
cd ../terraform

aws ssm start-session \
  --region us-east-1 \
  --target "$LOADGEN_INSTANCE_ID"
```

All commands below run inside the load-generator instance.

## 5. Prepare the load-generator instance

Wait for the instance bootstrap to finish:

```bash
sudo tail -100 /var/log/locust-bootstrap.log
```

The log should finish without an error and `/opt/venv/bin/locust` should
exist:

```bash
/opt/venv/bin/locust --version
```

Clone the repository and download the CSV:

```bash
sudo mkdir -p /opt/hof-loadtest
sudo chown "$USER":"$USER" /opt/hof-loadtest

git clone https://github.com/uddithmachiraju/hall-of-fame.git \
  /opt/hof-loadtest/repo

cd /opt/hof-loadtest/repo

aws s3 cp \
  "s3://<users-bucket>/users.csv" \
  backend/tests/load_tests/users.csv

chmod 600 backend/tests/load_tests/users.csv
```

Replace `<users-bucket>` with the value of `USERS_BUCKET`.

## 6. Run Locust

Load the environment created by Terraform:

```bash
source /etc/profile.d/bench.sh

export CSV_PATH="$PWD/backend/tests/load_tests/users.csv"
export GAME_ID="football"
export BASE_URL="$BENCH_TARGET_HOST"
export USER_LIMIT=1000
```

Run the interactive web UI:

```bash
/opt/venv/bin/python -m locust \
  -f backend/tests/load_tests/workflow.py \
  --host="$BASE_URL"
```

The Locust web UI is available on port 8089. It is not publicly exposed;
use an SSM port-forwarding session if access is needed:

```bash
aws ssm start-session \
  --region us-east-1 \
  --target "$LOADGEN_INSTANCE_ID" \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["8089"],"localPortNumber":["8089"]}'
```

Then open `http://localhost:8089`.

For a headless test:

```bash
/opt/venv/bin/python -m locust \
  -f backend/tests/load_tests/workflow.py \
  --host="$BASE_URL" \
  --processes=-1 \
  --headless \
  --users 1000 \
  --spawn-rate 50 \
  --run-time 10m \
  --csv results
```

`--processes=-1` uses every CPU core on the load-generator instance.

## 7. Monitor the test

Check application and load-generator CPU:

```bash
htop
```

Check the application target health:

```bash
aws elbv2 describe-target-health \
  --region us-east-1 \
  --target-group-arn "<target-group-arn>"
```

Get the target group ARN from Terraform:

```bash
cd ../terraform
terraform output -json
```

If CPU remains saturated on the load-generator instance, increase
`locust_instance_type` or set `locust_instance_count` to more than one.

For distributed Locust across multiple instances, use one instance as the
master and the others as workers:

```bash
# Master
/opt/venv/bin/python -m locust \
  -f backend/tests/load_tests/workflow.py \
  --host="$BASE_URL" \
  --master \
  --expect-workers=2

# Worker on each other instance
/opt/venv/bin/python -m locust \
  -f backend/tests/load_tests/workflow.py \
  --host="$BASE_URL" \
  --worker \
  --master-host=<master-private-ip>
```

The load-generator security group must allow Locust distributed-mode traffic
between instances. The current Terraform configuration does not add that
rule, so use one load-generator instance unless that rule is added.

## 8. Remove the credential handoff

Delete the uploaded CSV and private bucket after the test:

```bash
aws s3 rm "s3://$USERS_BUCKET/users.csv"
aws s3api delete-bucket --bucket "$USERS_BUCKET"
```

Remove the temporary IAM policy:

```bash
aws iam delete-role-policy \
  --role-name "$EC2_ROLE_NAME" \
  --policy-name LocustUsersRead
```

Remove the load-generator instance:

```bash
cd ../terraform

# Edit terraform.tfvars:
# locust_instance_count = 0

terraform apply
```

Delete the local CSV copy when it is no longer needed:

```bash
rm -f backend/tests/load_tests/users.csv
```
