# vpcloud_client.ClustersAPI

Per-cluster URIs are relative to the regional endpoint that serves the cluster, *https://&lt;region&gt;.observatory.voltagepark.com*, or to `Configuration.observatory_host` when it is set. `ClustersAPI` URIs use `Configuration.observatory_host`. Org-wide `MetricsAPI` URIs use `Configuration.observatory_org_host`, *https://observatory.voltagepark.com* by default. `ClustersAPI.resolve_clusters()` reports the regional endpoint that serves each cluster. These APIs don't need a region, and an unknown one doesn't break them.

Method | HTTP request | Description
------------- | ------------- | -------------
[**resolve_clusters**](ClustersAPI.md#resolve_clusters) | **GET** /v1/clusters | List your clusters


# **resolve_clusters**
> ObservatoryV1ResolveClustersResponse resolve_clusters()

List your clusters

Lists the clusters your organization owns, the regional endpoint that serves each one, and whether its metrics and logs can be queried yet.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.observatory_v1_resolve_clusters_response import ObservatoryV1ResolveClustersResponse
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID and VPCLOUD_CLIENT_SECRET (or ~/.voltagepark/credentials); uses VPCLOUD_REGION's Observability endpoint.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.ClustersAPI(api_client)

    try:
        # List your clusters
        api_response = api_instance.resolve_clusters()
        print("The response of ClustersAPI->resolve_clusters:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling ClustersAPI->resolve_clusters: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

[**ObservatoryV1ResolveClustersResponse**](ObservatoryV1ResolveClustersResponse.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | OK |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

