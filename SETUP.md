# AWS Deployment and Load-Test Setup

For running Locust on an AWS load-generator instance instead of the local
machine, see [LOCUST_AWS.md](LOCUST_AWS.md).

This guide creates a new AWS environment, seeds MongoDB, creates an
administrator and game, and runs Locust.

## Prerequisites

Install:

- AWS CLI v2
- Terraform 1.6 or newer
- Docker
- Python 3.12
- AWS Session Manager plugin

Verify the tools:

```bash
aws --version
terraform version
docker --version
python --version
session-manager-plugin --version
```

On Ubuntu or Debian WSL, install the Session Manager plugin with:

```bash
curl "https://s3.amazonaws.com/session-manager-downloads/plugin/latest/ubuntu_64bit/session-manager-plugin.deb" \
  -o /tmp/session-manager-plugin.deb

sudo dpkg -i /tmp/session-manager-plugin.deb
sudo apt-get -f install

rm /tmp/session-manager-plugin.deb
session-manager-plugin --version
```

If `session-manager-plugin` is not found after installation, add its
installation directory to your shell:

```bash
export PATH="/usr/local/sessionmanagerplugin/bin:$PATH"
echo 'export PATH="/usr/local/sessionmanagerplugin/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

Clone the repository:

```bash
git clone https://github.com/uddithmachiraju/hall-of-fame.git
cd hall-of-fame
```

## 1. Configure AWS

Create a named AWS profile:

```bash
aws configure --profile hof
```

Enter the AWS access key, secret key, region, and output format. Use
`us-east-1` as the default region.

Activate the profile:

```bash
export AWS_PROFILE=hof
export AWS_REGION=us-east-1

aws sts get-caller-identity
```

The AWS identity must have permission to create and manage:

- EC2 instances
- VPC and security groups
- Application Load Balancers
- Auto Scaling groups
- IAM roles and instance profiles
- ECR repositories
- CloudWatch resources
- Systems Manager sessions

The identity used to run `aws ssm start-session` also needs permission to
start and terminate sessions. An AWS administrator can attach this inline
policy to the IAM user:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "StartSessionManagerSessions",
      "Effect": "Allow",
      "Action": "ssm:StartSession",
      "Resource": [
        "arn:aws:ec2:us-east-1:713054633336:instance/i-05033799c7d28ca3e",
        "arn:aws:ssm:us-east-1::document/AWS-StartPortForwardingSession"
      ]
    },
    {
      "Sid": "TerminateOwnSessions",
      "Effect": "Allow",
      "Action": "ssm:TerminateSession",
      "Resource": "arn:aws:ssm:us-east-1:713054633336:session/${aws:username}-*"
    }
  ]
}
```

Replace the account ID and instance ID with the values from your own
Terraform output. For a reusable policy that allows sessions to every
instance in this stack, use the instance ARNs from
`terraform output ssm_connect_commands` instead.

## 2. Prepare Terraform

Do not reuse another developer's Terraform state. If state files exist in
the repository, move them to a backup location before creating a new
environment:

```bash
mkdir -p ../hall-of-fame-state-backup

if [ -f terraform/terraform.tfstate ]; then
  mv terraform/terraform.tfstate ../hall-of-fame-state-backup/
fi

if [ -f terraform/terraform.tfstate.backup ]; then
  mv terraform/terraform.tfstate.backup ../hall-of-fame-state-backup/
fi
```

Create a local Terraform configuration:

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
```

Find your public IP:

```bash
curl -s https://checkip.amazonaws.com
```

Edit `terraform.tfvars`. Replace `YOUR.PUBLIC.IP.ADDRESS` with the address
returned above:

```hcl
region      = "us-east-1"
name_prefix = "leaderboard-bench"

client_cidr_blocks = ["YOUR.PUBLIC.IP.ADDRESS/32"]

enable_autoscaling   = true
asg_min_size         = 2
asg_desired_capacity = 2
asg_max_size         = 3
asg_cpu_target       = 60

app_instance_type     = "c6i.4xlarge"
nginx_instance_type   = "c6i.2xlarge"
redis_instance_type   = "c6i.2xlarge"
mongo_instance_type   = "m6i.large"
locust_instance_count = 0

vcpu_quota = 64
```

The maximum planned usage is 58 vCPUs:

```text
3 x c6i.4xlarge = 48
1 x c6i.2xlarge = 8
1 x m6i.large   = 2
Total           = 58
```

The AWS account must have enough quota for the instance families used.

## 3. Create the AWS infrastructure

```bash
terraform init
terraform validate
terraform plan
terraform apply
```

Save the public application URL:

```bash
export BASE_URL="$(terraform output -raw target_host_public)"
echo "$BASE_URL"
```

Check the application:

```bash
curl -i "$BASE_URL/openapi.json"
```

The health endpoint should return HTTP 200.

## 4. Build and push the application image

Terraform creates the ECR repository, but the application image must be
pushed separately.

```bash
cd ../backend

export ECR_REPOSITORY="$(cd ../terraform && terraform output -raw ecr_repository_url)"
export ECR_REGISTRY="$(echo "$ECR_REPOSITORY" | cut -d/ -f1)"

aws ecr get-login-password --region "$AWS_REGION" |
  docker login --username AWS --password-stdin "$ECR_REGISTRY"

docker build --platform linux/amd64 \
  -t "$ECR_REPOSITORY:latest" .

docker push "$ECR_REPOSITORY:latest"
```

Application instances retry the image pull automatically. Wait until this
returns HTTP 200:

```bash
curl -i "$BASE_URL/openapi.json"
```

## 5. Open the MongoDB tunnel

Display the MongoDB tunnel command:

```bash
cd ../terraform
terraform output ssm_port_forward_commands
```

Run the MongoDB command in a separate terminal. It will resemble:

```bash
aws ssm start-session \
  --region us-east-1 \
  --target <mongo-instance-id> \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["27017"],"localPortNumber":["27018"]}'
```

Leave that terminal running.

Verify the tunnel:

```bash
curl -sS http://localhost:27018
```

A MongoDB protocol error from `curl` is expected. Verify the connection with
Python:

```bash
cd ../backend

python3 -c "
from pymongo import MongoClient
client = MongoClient('mongodb://localhost:27018/throttlex', serverSelectionTimeoutMS=5000)
print(client.admin.command('ping'))
"
```

Expected output:

```text
{'ok': 1.0}
```

## 6. Create the Python environment

From the `backend` directory:

```bash
python -m venv .venv
source .venv/Scripts/activate

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

The Terraform MongoDB instance has no authentication. Export these values
for the seeding scripts:

```bash
export MONGO_URI='mongodb://localhost:27018/throttlex'
export MONGO_USER=''
export MONGO_PASSWORD=''
export MONGO_DB='throttlex'

export SMTP_USERNAME='unused'
export SMTP_PASSWORD='unused'
export SMTP_FROM_EMAIL='bench@example.com'

export JWT_SECRET_KEY='local-seeding-only-secret'
export REDIS_URL='redis://localhost:6379/0'
```

## 7. Create the users

Run the seeding script:

```bash
python -m tests.scripts.load_users
```

The command prints a plaintext password shared by all 1,000 users. Store that
password securely.

The script creates:

```text
backend/tests/scripts/users.csv
```

Copy it to the Locust directory:

```bash
cp tests/scripts/users.csv tests/load_tests/users.csv
chmod 600 tests/load_tests/users.csv
```

Verify the CSV:

```bash
wc -l tests/load_tests/users.csv
head -n 3 tests/load_tests/users.csv
```

It should contain one header and 1,000 user rows.

Verify MongoDB:

```bash
python3 -c "
from pymongo import MongoClient
db = MongoClient('mongodb://localhost:27018/throttlex').get_default_database()
print('Users:', db.users.count_documents({}))
"
```

Expected output:

```text
Users: 1000
```

The CSV contains plaintext passwords. Do not commit it.

## 8. Create the administrator

Run:

```bash
python -m tests.scripts.create_admin \
  --email 'uddithmachiraju@gmail.com' \
  --username 'uddithmachiraju' \
  --full-name 'Sanjay Uddith Raju M' \
  --mongo-uri 'mongodb://localhost:27018/throttlex'
```

Enter the administrator password twice when prompted.

## 9. Create a game

Log in as the administrator:

```bash
read -r -s -p 'Admin password: ' ADMIN_PASSWORD
echo

LOGIN_RESPONSE=$(curl -sS -X POST "$BASE_URL/auth/login" \
  -H 'Content-Type: application/json' \
  -d "{\"email\":\"uddithmachiraju@gmail.com\",\"password\":\"$ADMIN_PASSWORD\"}")

export ACCESS_TOKEN=$(printf '%s' "$LOGIN_RESPONSE" |
  python -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
```

Create the game:

```bash
curl -sS -X POST "$BASE_URL/games/create" \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"slug":"cricket","name":"Cricket"}'
```

Verify the game:

```bash
curl -sS "$BASE_URL/games/" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Use `football` as the Locust game ID.

## 10. Run Locust locally

From `backend`:

```bash
export CSV_PATH="$PWD/tests/load_tests/users.csv"
export GAME_ID='football'

python -m locust \
  -f tests/load_tests/workflow.py \
  --host="$BASE_URL" \
  --processes=-1
```

For a headless test:

```bash
python -m locust \
  -f tests/load_tests/workflow.py \
  --host="$BASE_URL" \
  --processes=-1 \
  --headless \
  --users 1000 \
  --spawn-rate 50 \
  --run-time 10m
```

## 11. Useful Terraform outputs

From the `terraform` directory:

```bash
terraform output -raw target_host_public
terraform output -raw mongo_uri
terraform output -raw redis_url
terraform output ssm_port_forward_commands
terraform output ssm_connect_commands
terraform output -raw vcpu_peak
```

## 12. Destroy the environment

When finished:

```bash
cd ../terraform
terraform destroy
```

Do not destroy an environment whose Terraform state belongs to another
developer or shared account.
