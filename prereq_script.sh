# Sign in + pick subscription
az login
SUB="<your-subscription-id>"
az account set --subscription "$SUB"

# Create state RG + Storage + Container (names can be anything globally unique)
RG_STATE="tfstate-rg"
LOC="eastus"
SA_STATE="tfstate$RANDOM"
CN_STATE="tfstate"

az group create -n $RG_STATE -l $LOC
az storage account create -g $RG_STATE -n $SA_STATE -l $LOC --sku Standard_LRS
az storage container create --account-name $SA_STATE --name $CN_STATE

# Get access key for backend (use in the workflow)
SA_KEY=$(az storage account keys list -g $RG_STATE -n $SA_STATE --query "[0].value" -o tsv)
echo "$SA_KEY"

# Create app + SP
APP_NAME="gh-oidc-terraform"
APP_ID=$(az ad app create --display-name "$APP_NAME" --query appId -o tsv)
az ad sp create --id "$APP_ID"
TENANT_ID=$(az account show --query tenantId -o tsv)

# Add a federated credential for the repo’s main branch
# Replace OWNER and REPO
OWNER="YourGitHubUserOrOrg"
REPO="your-repo"
cat > fc.json <<EOF
{
  "name": "github-oidc-main",
  "issuer": "https://token.actions.githubusercontent.com",
  "subject": "repo:$OWNER/$REPO:ref:refs/heads/main",
  "audiences": ["api://AzureADTokenExchange"]
}
EOF
az ad app federated-credential create --id "$APP_ID" --parameters fc.json

# Choose the scope (RG recommended)
RG_INFRA="tesla-rg"   # or the RG you’ll deploy into; Terraform can also create it
# Role assign
az role assignment create \
  --assignee "$APP_ID" \
  --role "Owner" \
  --resource-group "$RG_INFRA"

#You can list/verify role assignments with az role assignment list
