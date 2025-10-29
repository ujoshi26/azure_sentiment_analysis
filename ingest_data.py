# requirements: requests, azure-eventhub
import os, json, requests, datetime as dt
from azure.eventhub import EventHubProducerClient, EventData
import pandas as pd
import json
import csv

# Replace with your Event Hubs namespace connection string and Event Hub name
#EVENT_HUBS_NAMESPACE_CONNECTION_STRING = "Endpoint=sb://<your-namespace>.servicebus.windows.net/;SharedAccessKeyName=<your-key-name>;SharedAccessKey=<your-shared-access-key>"
#EVENT_HUB_NAME = "<your-event-hub-name>"

EH_CONN = os.environ["EH_CONN_STR"]       # from Event Hubs SAS
EH_NAME = os.environ["EH_NAME"]           # tesla-feedback
BASE = "https://api.nhtsa.gov/complaints/complaintsByVehicle"

csv_file = "output.csv"

def fetch(make, model, year):
    url = f"{BASE}?make={make}&model={model}&modelYear={year}"
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    return r.json().get("results", []) or r.json().get("Results", [])

def send_to_eventhub():
    producer = EventHubProducerClient.from_connection_string(
        conn_str=EH_CONN,
        eventhub_name=EH_NAME
    )    
    try:
        event_data_batch = producer.create_batch()
        for i in range(5):
            event_data_batch.add(EventData(f"Event {i + 1} from connection string"))
        producer.send_batch(event_data_batch)
        print("Events sent successfully using connection string.")
    finally:
        producer.close()

def sendToEventHub(targets):
    producer = EventHubProducerClient.from_connection_string(conn_str=EH_CONN, eventhub_name=EH_NAME)
    with producer:
        for make, model, year in targets:
            for item in fetch(make, model, year):
                doc = {
                    "source":"nhtsa",
                    "ingestedAt": dt.datetime.utcnow().isoformat()+"Z",
                    "make": make, "model": model, "year": year,
                    "raw": item
                }
                producer.send_batch([EventData(json.dumps(doc))])

def saveToCsv(targets):
    #field_names=["source","ingestedAt","make","raw"]
    #with open('output.csv',mode='w',newline='') as file:
    #    writer = csv.DictWriter(file,fieldnames=field_names)
    #    writer.writeheader()            
    # Load JSON data into a pandas DataFrame
    for make, model, year in targets:
        for item in fetch(make, model, year):
            doc = {
                "source":"nhtsa",
                "ingestedAt": dt.datetime.now().isoformat()+"Z",
                "make": make, "model": model, "year": year,
                "raw": item
            }
            print(type(doc))
           #writer.writerows(doc) #Problem: This dictionary object has nested json objects
            #Using dataframe approach
            data = json.dumps(doc) #for a dictionary object 
            df = pd.read_json(data)
            # index=False prevents writing the DataFrame index as a column in the CSV
            df.to_csv('output.csv', index=False) 

    print("CSV file 'output.csv' created successfully.")

def saveToJSON(targets):
    # Save the data to a JSON file
    for make, model, year in targets:
        for item in fetch(make, model, year):
            json_data = json.dumps(item)
            print(json_data)
        with open("output2.json", "w") as json_file:
            json.dump(json_data, json_file, indent=4) # indent for pretty printing

def main():
    targets = [("TESLA","MODEL 3",2023),("TESLA","MODEL Y",2023)]
    #saveToCsv(targets)
    saveToJSON(targets)

if __name__ == "__main__":
    main()
