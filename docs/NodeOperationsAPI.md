# vpcloud_client.NodeOperationsAPI

All URIs are relative to your region's API endpoint, for example *https://api.iad1.voltagepark.com*. Set `Configuration(region=...)` or `VPCLOUD_REGION` to pick it.

Method | HTTP request | Description
------------- | ------------- | -------------
[**create_node_power_operation**](NodeOperationsAPI.md#create_node_power_operation) | **POST** /v1/fleets/{fleetId}/nodes/{nodeId}/power | Queue a node power operation


# **create_node_power_operation**
> NodePowerOperationQueued create_node_power_operation(fleet_id, node_id, idempotency_key, node_power_operation)

Queue a node power operation

Queues a power transition on a node. Valid transitions depend on the node's current power state. Requires the Administrator role. Requests from Users are rejected with 403. Unknown reset types are rejected with 400.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.node_power_operation import NodePowerOperation
from vpcloud_client.models.node_power_operation_queued import NodePowerOperationQueued
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.NodeOperationsAPI(api_client)
    fleet_id = '900e8eac-2b1f-421f-a635-72556268b41f' # str | Fleet identifier
    node_id = 'g311' # str | Node identifier (from list nodes response)
    idempotency_key = 'idempotency_key_example' # str | Unique key for idempotent retries. Required for power operations.
    node_power_operation = vpcloud_client.NodePowerOperation() # NodePowerOperation | 

    try:
        # Queue a node power operation
        api_response = api_instance.create_node_power_operation(fleet_id, node_id, idempotency_key, node_power_operation)
        print("The response of NodeOperationsAPI->create_node_power_operation:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling NodeOperationsAPI->create_node_power_operation: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **node_id** | **str**| Node identifier (from list nodes response) | 
 **idempotency_key** | **str**| Unique key for idempotent retries. Required for power operations. | 
 **node_power_operation** | [**NodePowerOperation**](NodePowerOperation.md)|  | 

### Return type

[**NodePowerOperationQueued**](NodePowerOperationQueued.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: application/json
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Idempotent replay — the operation already completed. The response body contains the terminal outcome. |  -  |
**202** | Power operation accepted and queued. |  -  |
**400** | Invalid request body or unknown resetType |  -  |
**403** | Authenticated but the caller does not have the Administrator role |  -  |
**404** | Fleet or node not found, or the fleet has not been provisioned yet |  -  |
**409** | The request conflicts with the node&#39;s current state (for example, another power operation is queued or running), or a request with the same Idempotency-Key is still in progress. |  -  |
**422** | Idempotency-Key already used with a different request body, method, path, or organization |  -  |
**423** | Another operation is preventing power actions on this node. |  -  |
**500** | Internal failure before the upstream call |  -  |
**502** | The node&#39;s power controller returned an error or could not be reached |  -  |
**503** | A 503 alone does not confirm failure. If the response includes an operationId, check the matching lastOperation on GET. Start a new operation with a new Idempotency-Key only if you confirm it is still needed. If the outcome is uncertain, retry the same request with the original key. After 24 hours, check the operation first: even the same key can run it again. |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

