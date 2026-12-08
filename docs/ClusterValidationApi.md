# vpcloud_client.ClusterValidationApi

All URIs are relative to your region's API endpoint, for example *https://api.iad1.voltagepark.com*. Set `Configuration(region=...)` or `VPCLOUD_REGION` to pick it.

Method | HTTP request | Description
------------- | ------------- | -------------
[**get_cluster_validation_detail**](ClusterValidationApi.md#get_cluster_validation_detail) | **GET** /v1/fleets/{fleetId}/cluster-validation/{validationId}/details | Get cluster validation run details
[**get_cluster_validation_report**](ClusterValidationApi.md#get_cluster_validation_report) | **GET** /v1/fleets/{fleetId}/cluster-validation/{validationId}/report | Get cluster validation run report
[**list_cluster_validation_tests**](ClusterValidationApi.md#list_cluster_validation_tests) | **GET** /v1/fleets/{fleetId}/cluster-validation/tests | List available cluster validation tests
[**list_cluster_validations**](ClusterValidationApi.md#list_cluster_validations) | **GET** /v1/fleets/{fleetId}/cluster-validation | List recent cluster validation runs
[**trigger_cluster_validation**](ClusterValidationApi.md#trigger_cluster_validation) | **POST** /v1/fleets/{fleetId}/cluster-validation | Start a cluster validation run


# **get_cluster_validation_detail**
> ClusterValidationDetail get_cluster_validation_detail(fleet_id, validation_id)

Get cluster validation run details

Returns the full detail for a specific cluster-validation run on your fleet: run state, the node names included, whether it was a Kubernetes-aware run, and timestamps.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.cluster_validation_detail import ClusterValidationDetail
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.ClusterValidationApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    validation_id = 56 # int | Cluster-validation run id (from the trigger or list response).

    try:
        # Get cluster validation run details
        api_response = api_instance.get_cluster_validation_detail(fleet_id, validation_id)
        print("The response of ClusterValidationApi->get_cluster_validation_detail:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling ClusterValidationApi->get_cluster_validation_detail: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **validation_id** | **int**| Cluster-validation run id (from the trigger or list response). | 

### Return type

[**ClusterValidationDetail**](ClusterValidationDetail.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Cluster-validation run detail |  -  |
**400** | Fleet does not support cluster validation, or the validation id is invalid |  -  |
**401** | Authentication required |  -  |
**404** | Fleet or validation run not found |  -  |
**500** | Internal server error |  -  |
**502** | Upstream service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **get_cluster_validation_report**
> Dict[str, object] get_cluster_validation_report(fleet_id, validation_id)

Get cluster validation run report

Returns the per-node pass/fail report for a specific cluster-validation run on your fleet, including a summary for each result. When a result has no summary available (for example, a test that could not run), a generic message is returned in its place.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.ClusterValidationApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    validation_id = 56 # int | Cluster-validation run id (from the trigger or list response).

    try:
        # Get cluster validation run report
        api_response = api_instance.get_cluster_validation_report(fleet_id, validation_id)
        print("The response of ClusterValidationApi->get_cluster_validation_report:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling ClusterValidationApi->get_cluster_validation_report: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **validation_id** | **int**| Cluster-validation run id (from the trigger or list response). | 

### Return type

**Dict[str, object]**

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Cluster-validation report |  -  |
**400** | Fleet does not support cluster validation, or the validation id is invalid |  -  |
**401** | Authentication required |  -  |
**404** | Fleet or validation run not found |  -  |
**500** | Internal server error |  -  |
**502** | Upstream service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **list_cluster_validation_tests**
> Dict[str, object] list_cluster_validation_tests(fleet_id)

List available cluster validation tests

Lists the cluster-validation tests available for your fleet, grouped by category, each with a short description. Which tests are returned depends on the fleet's type.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.ClusterValidationApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier

    try:
        # List available cluster validation tests
        api_response = api_instance.list_cluster_validation_tests(fleet_id)
        print("The response of ClusterValidationApi->list_cluster_validation_tests:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling ClusterValidationApi->list_cluster_validation_tests: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 

### Return type

**Dict[str, object]**

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Available cluster-validation tests grouped by category |  -  |
**401** | Authentication required |  -  |
**404** | Fleet not found |  -  |
**500** | Internal server error |  -  |
**502** | Upstream service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **list_cluster_validations**
> ClusterValidationListResponse list_cluster_validations(fleet_id)

List recent cluster validation runs

Returns up to the 10 most recent cluster-validation runs for your fleet, newest first.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.cluster_validation_list_response import ClusterValidationListResponse
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.ClusterValidationApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier

    try:
        # List recent cluster validation runs
        api_response = api_instance.list_cluster_validations(fleet_id)
        print("The response of ClusterValidationApi->list_cluster_validations:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling ClusterValidationApi->list_cluster_validations: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 

### Return type

[**ClusterValidationListResponse**](ClusterValidationListResponse.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Recent cluster-validation runs (max 10, newest first). |  -  |
**400** | Fleet does not support cluster validation |  -  |
**401** | Authentication required |  -  |
**404** | Fleet not found |  -  |
**500** | Internal server error |  -  |
**502** | Upstream service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **trigger_cluster_validation**
> ClusterValidationResponse trigger_cluster_validation(fleet_id, idempotency_key=idempotency_key, customer_trigger_cluster_validation_request=customer_trigger_cluster_validation_request)

Start a cluster validation run

Starts a cluster-validation run against your fleet's nodes and returns the run id (use it to poll status, view details, or fetch the report). Runs are always multi-host. An optional node subset and an optional list of tests (from the test catalog) are honored; omit the tests to run the default set. Kubernetes-aware runs require a Kubernetes-enabled fleet; the required cluster credential is obtained automatically.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.cluster_validation_response import ClusterValidationResponse
from vpcloud_client.models.customer_trigger_cluster_validation_request import CustomerTriggerClusterValidationRequest
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.ClusterValidationApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    idempotency_key = '123e4567-e89b-12d3-a456-426614174000' # str | Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. (optional)
    customer_trigger_cluster_validation_request = vpcloud_client.CustomerTriggerClusterValidationRequest() # CustomerTriggerClusterValidationRequest | Optional run parameters. Omit the body to validate all fleet nodes with the default set of tests. (optional)

    try:
        # Start a cluster validation run
        api_response = api_instance.trigger_cluster_validation(fleet_id, idempotency_key=idempotency_key, customer_trigger_cluster_validation_request=customer_trigger_cluster_validation_request)
        print("The response of ClusterValidationApi->trigger_cluster_validation:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling ClusterValidationApi->trigger_cluster_validation: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **idempotency_key** | **str**| Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. | [optional] 
 **customer_trigger_cluster_validation_request** | [**CustomerTriggerClusterValidationRequest**](CustomerTriggerClusterValidationRequest.md)| Optional run parameters. Omit the body to validate all fleet nodes with the default set of tests. | [optional] 

### Return type

[**ClusterValidationResponse**](ClusterValidationResponse.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: application/json
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**202** | Validation run accepted and started. |  -  |
**400** | Fleet does not support cluster validation, or the request is invalid |  -  |
**401** | Authentication required |  -  |
**404** | Fleet not found |  -  |
**409** | A cluster validation is already running for this fleet |  -  |
**412** | GPU validation has not finished on one or more of the target nodes, so the run cannot start. The message names each node and its state. Retry once validation has finished on those nodes, or leave them out of the run with &#x60;nodeNames&#x60;. If a node failed GPU validation or stays blocked, contact support. |  -  |
**500** | Internal server error |  -  |
**502** | Upstream service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

