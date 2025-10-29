locals {
  # keep names globally unique where required
  suffix = random_string.suffix.result
}

resource "random_string" "suffix" {
  length  = 6
  upper   = false
  numeric = true
  special = false
}

# 1) Resource Group
resource "azurerm_resource_group" "rg" {
  name     = "${var.prefix}-rg-${local.suffix}"
  location = var.location
}

# 2) Storage (ADLS Gen2 via HNS)
resource "azurerm_storage_account" "st" {
  name                     = replace(lower("${var.prefix}st${local.suffix}"), "-", "")
  resource_group_name      = azurerm_resource_group.rg.name
  location                 = azurerm_resource_group.rg.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  min_tls_version          = "TLS1_2"
  allow_blob_public_access = false
  is_hns_enabled           = true  # enables Data Lake Gen2
}

resource "azurerm_storage_container" "raw" {
  name                  = "raw"
  storage_account_name  = azurerm_storage_account.st.name
  container_access_type = "private"
}

resource "azurerm_storage_container" "curated" {
  name                  = "curated"
  storage_account_name  = azurerm_storage_account.st.name
  container_access_type = "private"
}

# 3) Event Hubs (stream ingestion)
resource "azurerm_eventhub_namespace" "ehns" {
  name                = "${var.prefix}-ehns-${local.suffix}"
  resource_group_name = azurerm_resource_group.rg.name
  location            = azurerm_resource_group.rg.location
  sku                 = "Standard"
  capacity            = 1
}

resource "azurerm_eventhub" "eh" {
  name                = "tesla-feedback"
  namespace_name      = azurerm_eventhub_namespace.ehns.name
  resource_group_name = azurerm_resource_group.rg.name
  partition_count     = 2
  message_retention   = 1
}

# SAS rules (producer and consumer)
resource "azurerm_eventhub_authorization_rule" "send" {
  name                = "producer"
  eventhub_name       = azurerm_eventhub.eh.name
  namespace_name      = azurerm_eventhub_namespace.ehns.name
  resource_group_name = azurerm_resource_group.rg.name
  listen              = false
  send                = true
  manage              = false
}

resource "azurerm_eventhub_authorization_rule" "listen" {
  name                = "consumer"
  eventhub_name       = azurerm_eventhub.eh.name
  namespace_name      = azurerm_eventhub_namespace.ehns.name
  resource_group_name = azurerm_resource_group.rg.name
  listen              = true
  send                = false
  manage              = false
}

# 4) Azure AI Language (Text Analytics)
# NOTE: If you have never used Text Analytics in this subscription, you may need to accept terms in the portal once.
resource "azurerm_cognitive_account" "language" {
  name                = "${var.prefix}-lang-${local.suffix}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  kind                = "TextAnalytics"
  sku_name            = var.language_sku

  # keep defaults open for simplicity; harden with network_acls / private endpoints later
  public_network_access_enabled = true
}

# 5) Azure AI Search (Cognitive Search)
resource "azurerm_search_service" "search" {
  name                = "${var.prefix}-search-${local.suffix}"
  resource_group_name = azurerm_resource_group.rg.name
  location            = azurerm_resource_group.rg.location
  sku                 = var.search_sku
  partition_count     = 1
  replica_count       = 1
  public_network_access_enabled = true
}

# 6) (Optional) Bootstrap a simple Search index via REST
#     Requires: curl available on the machine running Terraform.
#     Uses stable data-plane API version 2024-07-01.
resource "null_resource" "search_index" {
  count = var.create_search_index ? 1 : 0

  triggers = {
    svc   = azurerm_search_service.search.name
    ep    = "https://${azurerm_search_service.search.name}.search.windows.net"
    key   = azurerm_search_service.search.primary_key
    ihash = filesha256("${path.module}/assets/search-index.json.tftpl")
  }

  provisioner "local-exec" {
    when    = create
    command = <<EOT
      set -euo pipefail
      mkdir -p ./generated
      INDEX_JSON=$(terraform -chdir="${path.module}" console <<< "templatefile(\"${path.module}/assets/search-index.json.tftpl\", { index_name = \"tesla-feedback\" })" | tail -n +2)
      echo "$INDEX_JSON" > ./generated/index.json
      curl -sS -X PUT "${self.triggers.ep}/indexes/${replace("tesla-feedback", " ", "%20")}?api-version=2024-07-01" \
        -H "Content-Type: application/json" \
        -H "api-key: ${self.triggers.key}" \
        --data-binary @./generated/index.json \
        | jq '.' || true
    EOT
    interpreter = ["/bin/bash", "-c"]
  }
}

# —— Client info for access policies ——
data "azurerm_client_config" "current" {}

# —— Function prerequisites ——
resource "azurerm_storage_account" "stfunc" {
  count                    = var.enable_function_app ? 1 : 0
  name                     = replace(lower("${var.prefix}func${local.suffix}"), "-", "")
  resource_group_name      = azurerm_resource_group.rg.name
  location                 = azurerm_resource_group.rg.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  min_tls_version          = "TLS1_2"
  allow_blob_public_access = false
}

resource "azurerm_service_plan" "plan" {
  count               = var.enable_function_app ? 1 : 0
  name                = "${var.prefix}-plan-${local.suffix}"
  resource_group_name = azurerm_resource_group.rg.name
  location            = azurerm_resource_group.rg.location
  os_type             = "Linux"
  sku_name            = "Y1"   # Consumption
}

# —— Key Vault ——
resource "azurerm_key_vault" "kv" {
  count                        = var.enable_key_vault ? 1 : 0
  name                         = "${var.prefix}-kv-${local.suffix}"
  location                     = azurerm_resource_group.rg.location
  resource_group_name          = azurerm_resource_group.rg.name
  tenant_id                    = data.azurerm_client_config.current.tenant_id
  sku_name                     = "standard"
  purge_protection_enabled     = true
  soft_delete_retention_days   = 7
  public_network_access_enabled = true
}

# Allow the deploying principal to set secrets
resource "azurerm_key_vault_access_policy" "deployer" {
  count        = var.enable_key_vault ? 1 : 0
  key_vault_id = azurerm_key_vault.kv[0].id
  tenant_id    = data.azurerm_client_config.current.tenant_id
  object_id    = data.azurerm_client_config.current.object_id

  secret_permissions = ["Get", "List", "Set", "Delete", "Purge", "Recover"]
}

# —— Secrets populated from created resources ——
resource "azurerm_key_vault_secret" "eh_producer" {
  count        = var.enable_key_vault ? 1 : 0
  name         = "eh-producer"
  value        = azurerm_eventhub_authorization_rule.send.primary_connection_string
  key_vault_id = azurerm_key_vault.kv[0].id
}

resource "azurerm_key_vault_secret" "eh_consumer" {
  count        = var.enable_key_vault ? 1 : 0
  name         = "eh-consumer"
  value        = azurerm_eventhub_authorization_rule.listen.primary_connection_string
  key_vault_id = azurerm_key_vault.kv[0].id
}

resource "azurerm_key_vault_secret" "language_endpoint" {
  count        = var.enable_key_vault ? 1 : 0
  name         = "language-endpoint"
  value        = azurerm_cognitive_account.language.endpoint
  key_vault_id = azurerm_key_vault.kv[0].id
}

resource "azurerm_key_vault_secret" "language_key" {
  count        = var.enable_key_vault ? 1 : 0
  name         = "language-key"
  value        = azurerm_cognitive_account.language.primary_access_key
  key_vault_id = azurerm_key_vault.kv[0].id
}

resource "azurerm_key_vault_secret" "search_endpoint" {
  count        = var.enable_key_vault ? 1 : 0
  name         = "search-endpoint"
  value        = "https://${azurerm_search_service.search.name}.search.windows.net"
  key_vault_id = azurerm_key_vault.kv[0].id
}

resource "azurerm_key_vault_secret" "search_key" {
  count        = var.enable_key_vault ? 1 : 0
  name         = "search-key"
  value        = azurerm_search_service.search.primary_key
  key_vault_id = azurerm_key_vault.kv[0].id
}

# —— Function App (Python) ——
resource "azurerm_linux_function_app" "func" {
  count               = var.enable_function_app ? 1 : 0
  name                = "${var.prefix}-func-${local.suffix}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  service_plan_id     = azurerm_service_plan.plan[0].id
  storage_account_name       = azurerm_storage_account.stfunc[0].name
  storage_account_access_key = azurerm_storage_account.stfunc[0].primary_access_key

  identity { type = "SystemAssigned" }

  site_config {
    application_stack {
      python_version = var.python_version
    }
    application_insights_key = null
    use_32_bit_worker        = false
    ftps_state               = "Disabled"
  }

  app_settings = {
    FUNCTIONS_WORKER_RUNTIME   = "python"
    WEBSITE_RUN_FROM_PACKAGE   = 1
    AzureWebJobsStorage        = azurerm_storage_account.stfunc[0].primary_connection_string
    EH_NAME                    = azurerm_eventhub.eh.name
    # Key Vault references (versionless URIs are OK and enable rotation)
    EH_CONN                    = "@Microsoft.KeyVault(SecretUri=https://${azurerm_key_vault.kv[0].name}.vault.azure.net/secrets/${azurerm_key_vault_secret.eh_producer[0].name})"
    LANG_ENDPOINT              = "@Microsoft.KeyVault(SecretUri=https://${azurerm_key_vault.kv[0].name}.vault.azure.net/secrets/${azurerm_key_vault_secret.language_endpoint[0].name})"
    LANG_KEY                   = "@Microsoft.KeyVault(SecretUri=https://${azurerm_key_vault.kv[0].name}.vault.azure.net/secrets/${azurerm_key_vault_secret.language_key[0].name})"
    SEARCH_ENDPOINT            = "@Microsoft.KeyVault(SecretUri=https://${azurerm_key_vault.kv[0].name}.vault.azure.net/secrets/${azurerm_key_vault_secret.search_endpoint[0].name})"
    SEARCH_KEY                 = "@Microsoft.KeyVault(SecretUri=https://${azurerm_key_vault.kv[0].name}.vault.azure.net/secrets/${azurerm_key_vault_secret.search_key[0].name})"
    INGEST_SCHEDULE_CRON       = var.ingest_schedule_cron
  }
}

# Allow the Function identity to read secrets
resource "azurerm_key_vault_access_policy" "func" {
  count        = var.enable_key_vault && var.enable_function_app ? 1 : 0
  key_vault_id = azurerm_key_vault.kv[0].id
  tenant_id    = data.azurerm_client_config.current.tenant_id
  object_id    = azurerm_linux_function_app.func[0].identity[0].principal_id

  secret_permissions = ["Get", "List"]
}

# Optional: grant Function identity data-plane rights to write blobs to the data lake
resource "azurerm_role_assignment" "func_blob_contrib" {
  count                = var.enable_function_app ? 1 : 0
  scope                = azurerm_storage_account.st.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_linux_function_app.func[0].identity[0].principal_id
}