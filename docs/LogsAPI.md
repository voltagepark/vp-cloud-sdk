# vpcloud_client.LogsAPI

Per-cluster URIs are relative to the regional endpoint that serves the cluster, *https://&lt;region&gt;.observatory.voltagepark.com*, or to `Configuration.observatory_host` when it is set. `ClustersAPI` URIs use `Configuration.observatory_host`. Org-wide `MetricsAPI` URIs use `Configuration.observatory_org_host`, *https://observatory.voltagepark.com* by default. `ClustersAPI.resolve_clusters()` reports the regional endpoint that serves each cluster. These APIs don't need a region, and an unknown one doesn't break them.

Method | HTTP request | Description
------------- | ------------- | -------------
[**query_logs**](LogsAPI.md#query_logs) | **POST** /v1/clusters/{cluster_id}/logs/query | Query logs


# **query_logs**
> ObservatoryV1LogsQueryResponse query_logs(cluster_id, logs_query_request)

Query logs

Runs a LogsQL query over one cluster's logs and returns the matching lines.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import datetime
import vpcloud_client
from vpcloud_client.models.logs_query_request import LogsQueryRequest
from vpcloud_client.models.observatory_v1_logs_query_response import ObservatoryV1LogsQueryResponse
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID and VPCLOUD_CLIENT_SECRET (or ~/.voltagepark/credentials); uses VPCLOUD_REGION's Observability endpoint.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.LogsAPI(api_client)
    now = datetime.datetime.now(datetime.timezone.utc)
    cluster_id = 'cluster_id_example' # str | Required, nonblank ID of a cluster your organization owns. For organization-wide metrics, use queryOrgMetrics or queryOrgMetricsRange.
    logs_query_request = vpcloud_client.LogsQueryRequest(query='error', start=now - datetime.timedelta(hours=1), end=now, limit=100) # LogsQueryRequest | 

    try:
        # Query logs
        api_response = api_instance.query_logs(cluster_id, logs_query_request)
        print("The response of LogsAPI->query_logs:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling LogsAPI->query_logs: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **cluster_id** | **str**| Required, nonblank ID of a cluster your organization owns. For organization-wide metrics, use queryOrgMetrics or queryOrgMetricsRange. | [required, nonblank]
 **logs_query_request** | [**LogsQueryRequest**](LogsQueryRequest.md)|  | 

### Return type

[**ObservatoryV1LogsQueryResponse**](ObservatoryV1LogsQueryResponse.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: application/json
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | OK |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

