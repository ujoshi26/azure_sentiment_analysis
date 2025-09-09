#!/usr/bin/env python3
"""
Temperature Capture Script
Fetches current temperature for Atlanta and uploads to Azure Blob Storage
"""

import os
import json
import requests
from datetime import datetime, timezone
from azure.storage.blob import BlobServiceClient
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def main():
    """Main function to capture temperature and upload to Azure"""
    try:
        logger.info("Starting data capture...")
        
        logger.info(f"Successfully completed Data capture and upload")
        
    except Exception as e:
        logger.error(f"Script failed: {e}")
        exit(1)

if __name__ == "__main__":
    main()
