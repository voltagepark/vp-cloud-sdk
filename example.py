import json
import vpcloud_client
from vpcloud_client.rest import ApiException

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (or ~/.voltagepark/credentials).
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.FleetsApi(api_client)

    try:
        # List your fleets
        api_response = api_instance.list_fleets()
        print("The response of FleetsApi->list_fleets:\n")
        # Convert response to dict for cleaner output
        print(json.dumps(api_response.model_dump(mode="json"), indent=2))
    except ApiException as e:
        print("Exception when calling FleetsApi->list_fleets: %s\n" % e)

