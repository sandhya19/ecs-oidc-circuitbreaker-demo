# AWS ECS Fargate CI/CD with GitHub OIDC, Security Scanning & Automated Rollbacks

A hands-on DevOps/Cloud Engineering reference project demonstrating three production CI/CD practices using **Python (Flask)**, **GitHub Actions**, **CloudFormation**, and **Amazon ECS Fargate**:

1. **Zero-Secret AWS Authentication (GitHub OIDC):** Exchanges short-lived GitHub JWT tokens for temporary AWS STS credentials—zero long-lived `AWS_ACCESS_KEY_ID` or `AWS_SECRET_ACCESS_KEY` stored in GitHub Secrets.
2. **Shift-Left Security Scanning:** Automatically scans dependencies (**Dependabot**), CloudFormation IaC (**Checkov**), and Docker container images (**Trivy**) before deployment.
3. **Zero-Downtime Application Rollbacks:** Pairs **Application Load Balancer (ALB) `/health` checks** with the **Amazon ECS Deployment Circuit Breaker** so broken container releases automatically roll back without dropping live user traffic.

---

## Architecture Overview

```text
GitHub Push (main)
   │
   ├──► Checkov (CloudFormation IaC misconfiguration scan)
   ├──► GitHub OIDC ──► AWS STS (Temporary IAM Role credentials)
   ├──► Docker Build ──► Trivy (CRITICAL CVE image scan) ──► Amazon ECR
   └──► CloudFormation Deploy ──► ECS Fargate Service (DeploymentCircuitBreaker enabled)
                                        │
                                  ALB (/health check)
                                   ├── Healthy (200) ──► Route live traffic
                                   └── Unhealthy (500) ──► Trip Circuit Breaker ──► Auto-Rollback to v1
```

---

## Repository Structure

```text
ecs-oidc-circuitbreaker-demo/
├── app/
│   ├── app.py               # Flask app with / and /health endpoints
│   ├── requirements.txt     # Python dependencies (Flask, Gunicorn)
│   └── Dockerfile           # Non-root Python 3.12-slim container image
├── infra/
│   ├── github-oidc.yaml     # Phase 1: GitHub OIDC Identity Provider & IAM Role
│   └── ecs-stack.yaml       # Phase 2: VPC, ALB, ECS Cluster, Task Definition & Service
└── .github/
    ├── dependabot.yml       # Automated pip & GitHub Actions dependency updates
    └── workflows/
        └── deploy.yml       # Full CI/CD pipeline (Checkov -> OIDC -> Trivy -> ECS)
```

---

## Prerequisites

- An **AWS Account** with **AWS CLI** configured locally
- A **GitHub Account** (with Actions enabled)

---

## Step-by-Step Setup

### 1. Find Your Immutable GitHub OIDC Identifiers
GitHub embeds permanent numeric User and Repository IDs into OIDC `sub` claims (`repo:<owner>@<owner_id>/<repo>@<repo_id>:*`) to prevent IAM role hijacking via username or repository renames.

Fetch your exact `sub` claim pattern:
```bash
curl -s https://github.com<YOUR_GITHUB_USER>/<YOUR_REPO_NAME> | \
  jq -r '"repo:\(.owner.login)@\(.owner.id)/\(.name)@\(.id):*"'
```

### 2. Bootstrap GitHub OIDC & IAM Role in AWS
Deploy `infra/github-oidc.yaml` once from your terminal using the `@id` values from Step 1:

```bash
aws cloudformation deploy \
  --template-file infra/github-oidc.yaml \
  --stack-name github-oidc-setup \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    GitHubOrg="<YOUR_GITHUB_USER>@<OWNER_ID>" \
    RepoName="<YOUR_REPO_NAME>@<REPO_ID>"
```

Retrieve the generated IAM Role ARN:
```bash
aws cloudformation describe-stacks \
  --stack-name github-oidc-setup \
  --query "Stacks[0].Outputs[0].OutputValue" \
  --output text
```

### 3. Configure & Push the Pipeline
1. In the GitHub repository, open **Settings → Secrets and variables → Actions** and add the two outputs from the bootstrap stack as repository secrets:
   - `AWS_ROLE_ARN`: the `DeployRoleArn` output.
   - `CFN_EXECUTION_ROLE_ARN`: the `CloudFormationExecutionRoleArn` output.
   These ARNs contain your AWS account ID and are deliberately kept out of the repository.
2. Ensure the `ecs-cicd-demo` ECR repository exists. If the earlier workflow has not already created it, create it once from your terminal:
   ```bash
   aws ecr create-repository --repository-name ecs-cicd-demo --image-scanning-configuration scanOnPush=true
   ```
3. Update `AWS_REGION` in `.github/workflows/deploy.yml` if needed.
4. Push to `main`:
   ```bash
   git add .
   git commit -m "Deploy v1.0.0 with OIDC, Checkov, Trivy, and ECS Circuit Breaker"
   git push -u origin main
   ```
5. Once the GitHub Actions workflow completes (~3–5 minutes), fetch your Application Load Balancer URL and verify `v1.0.0` is running:
   ```bash
   ALB_URL=\$(aws cloudformation describe-stacks \
     --stack-name ecs-cicd-demo-stack \
     --query "Stacks[0].Outputs[0].OutputValue" \
     --output text)

   curl \$ALB_URL
   # Expected: {"service":"ecs-demo","status":"running","version":"v1.0.0"}
   ```

---

## Testing the Automatic ECS Rollback (`v2.0.0`)

Simulate a faulty application release where `/health` returns HTTP `500`:

1. In `.github/workflows/deploy.yml`, update the CloudFormation parameter overrides:
   ```yaml
   AppVersion=v2.0.0 \
   SimulateHealthy=false
   ```
2. Commit and push to `main`:
   ```bash
   git add .github/workflows/deploy.yml
   git commit -m "Simulate broken v2.0.0 release to trigger ECS rollback"
   git push
   ```
3. Poll the ALB continuously in your terminal while watching **AWS Console -> ECS -> Clusters -> `demo-cluster` -> `python-demo-service` -> Deployments**:
   ```bash
   while true; do curl -s \$ALB_URL; echo ""; sleep 2; done
   ```
4. **What happens:**
   - ECS launches a `v2.0.0` container alongside `v1.0.0`.
   - The ALB sends health checks to `/health`, receives HTTP `500`, and refuses to route user traffic to `v2.0.0` (your `curl` loop continues returning `v1.0.0` with zero dropped requests).
   - The **ECS Deployment Circuit Breaker** detects repeated task health check failures, marks the deployment `FAILED`, terminates `v2.0.0`, and automatically rolls back to `v1.0.0`.

---

## Clean Up

Delete the CloudFormation stacks when finished to avoid ongoing ALB and ECS Fargate charges:

```bash
aws cloudformation delete-stack --stack-name ecs-cicd-demo-stack
aws cloudformation delete-stack --stack-name github-oidc-setup
```

---

## Official Documentation & References

- [GitHub Docs: Configuring OpenID Connect in Amazon Web Services](https://github.com)
- [AWS Actions: `configure-aws-credentials`](https://github.com)
- [Checkov CloudFormation Policy Index](https://checkov.io)
- [Aqua Security: Trivy GitHub Action](https://github.com)
- [AWS Docs: Amazon ECS Deployment Circuit Breaker](https://amazon.com)
