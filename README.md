Features:
Scheduled execution: Runs every hour using cron syntax, change the freqeuncy based on your need.
Manual trigger: Can be triggered manually via GitHub's workflow dispatch
Comprehensive data: Captures publicly available feedback on a product/service from various sources
Error handling: Includes proper logging and error handling
Timestamped files: Each record is stored with a unique timestamp-based filename
JSON format: Data is stored in a structured JSON format for easy processing

File Structure:
The ingested data will be stored in Azure Blob Storage with this structure:
Feedback/
├── 2024-03-15T14-00-00-123456Z.json
├── 2024-03-15T15-00-00-789012Z.json
└── ...
Each JSON file contains detailed product feedback information. The action will run reliably every hour and store historical data for analysis.

#Folder structure
/infra
  providers.tf
  variables.tf
  main.tf
  outputs.tf
  assets/
    search-index.json.tftpl
	
#Example terraform.tfvars
prefix   = "tesla"
location = "eastus"
# search_sku   = "standard"
# language_sku = "S"

#How to run bicep file?
#az deployment group create -g <rg> -f main.bicep

#How to use?
Create these files under a new /terraform folder.

az login (or set up SPN env vars) and then:
	cd terraform
	terraform init
	terraform apply -auto-approve

Grab outputs for your apps:

	eventhub_producer_connection_string → set as EH_CONN_STR
	eventhub_name → set as EH_NAME
	language_endpoint + language_key_primary
	search_endpoint + search_admin_key_primary

Ingest (Functions/any producer) → Event Hubs → process & call Text Analytics → store to ADLS and push documents to the Search index (matching assets/search-index.json.tftpl).
#==============================================
Notes & next steps
	Harden networking: private endpoints, firewall rules, managed identities, Key Vault for secrets.
	Add a Function App in Terraform to run your Python ingestion (NHTSA→Event Hubs) and enrichment pipeline.
	If you prefer batch indexing from ADLS, add: Search data source + indexer via REST and a skillset (Sentiment V3) instead of precomputing scores.
	Cost control: keep SKUs small, and consider reducing Event Hubs retention and partitions.
	
## (Add-on) Key Vault + Managed Identity + Python Function App
This add-on secures secrets, gives the Function a **system-assigned managed identity**, and wires **Key Vault references** for app settings. It also adds the Function’s required storage and an App Service Consumption plan.

> **What you get:**
> - `azurerm_key_vault` + access for the current deployer and the Function identity
> - Secrets for Event Hubs SAS, AI Language, and AI Search endpoints/keys
> - `azurerm_linux_function_app` (Python) on a Consumption plan (SKU `Y1`)
> - App settings referencing Key Vault secrets via `@Microsoft.KeyVault(SecretUri=...)`
> - Optional **Event Hub trigger** function (consumer) and **Timer** function (ingestor) code scaffolds

### variables.tf (add)
```hcl
variable "enable_key_vault" { type = bool, default = true }
variable "enable_function_app" { type = bool, default = true }
variable "python_version" { type = string, default = "3.10" }
# cron: every hour at minute 5
variable "ingest_schedule_cron" { type = string, default = "0 5 * * * *" }
===============================================================================
Next Steps:
	copy the canvas repo structure locally.
	terraform apply to provision.
	Set repo secrets AZURE_CLIENT_ID/TENANT_ID/SUBSCRIPTION_ID and vars AZ_RG + AZ_FUNC_NAME (from Terraform outputs).
	Push /function_app/** → triggers the deploy workflow.
Verify:
	KV references resolved (Function App → Configuration → Application settings: “Resolved”),
	Event Hub consumer is receiving and Search index shows docs.
	
======================
What to set in app settings (Key Vault references recommended)
	EH_CONN, EH_NAME
	REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USER_AGENT
	X_BEARER_TOKEN
	Optionally: REDDIT_SUBS, X_QUERY, DEFAULT_LOOKBACK_DAYS, ENABLE_REDDIT, ENABLE_X
	
=========================
High-level block diagram
A) Provisioning & CI/CD path
	flowchart LR
	Dev[You] --> Repo[GitHub Repo]
	Repo --> GA1[GitHub Actions: Terraform]
	GA1 --> AZ[Azure Subscription]
	AZ --> RG[(Resource Group)]
	RG --> ST[(Storage: ADLS Gen2)]
	RG --> EH[(Event Hubs)]
	RG --> LANG[(Azure AI Language)]
	RG --> SEARCH[(Azure AI Search)]
	RG --> KV[(Key Vault)]
	RG --> PLAN[(App Service Plan: Linux Consumption)]
	GA1 -.outputs.-> OUTS[[Terraform Outputs]]

	Repo --> GA2[GitHub Actions: Function ZIP Deploy]
	GA2 --> FUNC[Python Azure Function App]
	KV -->|Managed Identity: Get/List| FUNC
	OUTS -.configure-> GA2
B) Data path (runtime)
flowchart LR
	subgraph Sources
		NHTSA[NHTSA Complaints API]
		APP[App Store Reviews RSS]
		REDDIT[Reddit API]
		X[X/Twitter Stream]
		PLACES[Google Places Reviews]
	end


	TIMER[Timer Function: Ingest
	(HTTP calls to sources)] --> EH[Event Hubs]
	Sources --> TIMER

	EH --> ENRICH[Event Hub Trigger Function:
	Sentiment + Aspects]
	ENRICH --> LANG[Azure AI Language]
	ENRICH --> CURATED[(ADLS Gen2: curated JSON)]
	ENRICH --> SEARCH[Azure AI Search Index]
	SEARCH --> APPS[Dashboards/Apps (Power BI, Web, Jupyter)]

Flow
1. Timer Function fetches permitted public feedback (e.g., NHTSA) and publishes JSON to Event Hubs.
2. Event Hub Trigger Function consumes events, calls Azure AI Language for sentiment/opinion mining.
3. Enriched docs are written to ADLS Gen2 (curated) and upserted into Azure AI Search.
4. Power BI / apps query the Search index or read curated data for KPIs and drill‑downs.

C) Security & configuration (cross‑cutting)
	1. Key Vault holds connection strings & keys; Function uses system‑assigned identity with Get/List.
	2. App Settings in the Function reference KV secrets via @Microsoft.KeyVault(SecretUri=...).
	3. (Next pass) Private Endpoints + Private DNS for Storage, Search, Language, Key Vault; AAD/RBAC for Event Hubs (no SAS).
	
ASCII Fallback:
[Sources] -> [Timer Ingest Fn] -> [Event Hubs] -> [Enrichment Fn] -> (1) [Azure AI Language] -> (2) [ADLS Gen2: curated] -> (3) [Azure AI Search Index] -> [Power BI / Apps]

CI/CD: You -> GitHub Repo -> GA:Terraform -> Azure RG -> {ADLS, EH, Language, Search, Key Vault, Plan}
	Repo -> GA:ZipDeploy -> Function App (MSI) -> reads secrets from Key Vault