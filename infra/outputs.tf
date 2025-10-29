output "resource_group" {
  value = azurerm_resource_group.rg.name
}

output "eventhub_namespace" {
  value = azurerm_eventhub_namespace.ehns.name
}

output "eventhub_name" {
  value = azurerm_eventhub.eh.name
}

output "eventhub_producer_connection_string" {
  value     = azurerm_eventhub_authorization_rule.send.primary_connection_string
  sensitive = true
}

output "eventhub_consumer_connection_string" {
  value     = azurerm_eventhub_authorization_rule.listen.primary_connection_string
  sensitive = true
}

output "language_endpoint" {
  value = azurerm_cognitive_account.language.endpoint
}

output "language_key_primary" {
  value     = azurerm_cognitive_account.language.primary_access_key
  sensitive = true
}

output "search_endpoint" {
  value = "https://${azurerm_search_service.search.name}.search.windows.net"
}

output "search_admin_key_primary" {
  value     = azurerm_search_service.search.primary_key
  sensitive = true
}

output "storage_account_name" {
  value = azurerm_storage_account.st.name
}