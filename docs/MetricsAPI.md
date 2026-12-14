# vpcloud_client.MetricsAPI

Per-cluster URIs are relative to the regional endpoint that serves the cluster, *https://&lt;region&gt;.observatory.voltagepark.com*, or to `Configuration.observatory_host` when it is set. `ClustersAPI` URIs use `Configuration.observatory_host`. Org-wide `MetricsAPI` URIs use `Configuration.observatory_org_host`, *https://observatory.voltagepark.com* by default. `ClustersAPI.resolve_clusters()` reports the regional endpoint that serves each cluster. These APIs don't need a region, and an unknown one doesn't break them.

Method | HTTP request | Description
------------- | ------------- | -------------
[**list_metric_names**](MetricsAPI.md#list_metric_names) | **GET** /v1/metric-names | List your organization&#39;s metric names
[**query_metrics**](MetricsAPI.md#query_metrics) | **POST** /v1/clusters/{cluster_id}/query | Run an instant PromQL query
[**query_metrics_range**](MetricsAPI.md#query_metrics_range) | **POST** /v1/clusters/{cluster_id}/query_range | Run a range PromQL query
[**query_org_metrics**](MetricsAPI.md#query_org_metrics) | **POST** /v1/query | Run an instant PromQL query across your organization
[**query_org_metrics_range**](MetricsAPI.md#query_org_metrics_range) | **POST** /v1/query_range | Run a range PromQL query across your organization


# **list_metric_names**
> ObservatoryV1ListMetricNamesResponse list_metric_names()

List your organization's metric names

Lists distinct metric names seen since 00:00 UTC yesterday, in alphabetical order. Excludes Managed Kubernetes cluster metrics. A listed metric may not have a current sample.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.observatory_v1_list_metric_names_response import ObservatoryV1ListMetricNamesResponse
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID and VPCLOUD_CLIENT_SECRET (or ~/.voltagepark/credentials); no region needed.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.MetricsAPI(api_client)

    try:
        # List your organization's metric names
        api_response = api_instance.list_metric_names()
        print("The response of MetricsAPI->list_metric_names:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling MetricsAPI->list_metric_names: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

[**ObservatoryV1ListMetricNamesResponse**](ObservatoryV1ListMetricNamesResponse.md)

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

# **query_metrics**
> ObservatoryV1QueryResponse query_metrics(cluster_id, query_request)

Run an instant PromQL query

Evaluates a PromQL query over one cluster's metrics at a single point in time. The result is in Prometheus format.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.observatory_v1_query_response import ObservatoryV1QueryResponse
from vpcloud_client.models.query_request import QueryRequest
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID and VPCLOUD_CLIENT_SECRET (or ~/.voltagepark/credentials); no region needed.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.MetricsAPI(api_client)
    cluster_id = 'cluster_id_example' # str | Required, nonblank ID of a cluster your organization owns. For organization-wide metrics, use queryOrgMetrics or queryOrgMetricsRange.
    query_request = vpcloud_client.QueryRequest(query='count(up)') # QueryRequest | 

    try:
        # Run an instant PromQL query
        api_response = api_instance.query_metrics(cluster_id, query_request)
        print("The response of MetricsAPI->query_metrics:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling MetricsAPI->query_metrics: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **cluster_id** | **str**| Required, nonblank ID of a cluster your organization owns. For organization-wide metrics, use queryOrgMetrics or queryOrgMetricsRange. | [required, nonblank]
 **query_request** | [**QueryRequest**](QueryRequest.md)|  | 

### Return type

[**ObservatoryV1QueryResponse**](ObservatoryV1QueryResponse.md)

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

# **query_metrics_range**
> ObservatoryV1QueryRangeResponse query_metrics_range(cluster_id, query_range_request)

Run a range PromQL query

Evaluates a PromQL query over one cluster's metrics across a time range, at a fixed step. The result is in Prometheus format.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import datetime
import vpcloud_client
from vpcloud_client.models.observatory_v1_query_range_response import ObservatoryV1QueryRangeResponse
from vpcloud_client.models.query_range_request import QueryRangeRequest
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID and VPCLOUD_CLIENT_SECRET (or ~/.voltagepark/credentials); no region needed.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.MetricsAPI(api_client)
    now = datetime.datetime.now(datetime.timezone.utc)
    cluster_id = 'cluster_id_example' # str | Required, nonblank ID of a cluster your organization owns. For organization-wide metrics, use queryOrgMetrics or queryOrgMetricsRange.
    query_range_request = vpcloud_client.QueryRangeRequest(query='count(up)', start=now - datetime.timedelta(hours=1), end=now, step='60s') # QueryRangeRequest | 

    try:
        # Run a range PromQL query
        api_response = api_instance.query_metrics_range(cluster_id, query_range_request)
        print("The response of MetricsAPI->query_metrics_range:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling MetricsAPI->query_metrics_range: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **cluster_id** | **str**| Required, nonblank ID of a cluster your organization owns. For organization-wide metrics, use queryOrgMetrics or queryOrgMetricsRange. | [required, nonblank]
 **query_range_request** | [**QueryRangeRequest**](QueryRangeRequest.md)|  | 

### Return type

[**ObservatoryV1QueryRangeResponse**](ObservatoryV1QueryRangeResponse.md)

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

# **query_org_metrics**
> ObservatoryV1QueryResponse query_org_metrics(query_request)

Run an instant PromQL query across your organization

Evaluates a PromQL query over all of your organization's metrics, including metrics not tied to a single cluster, at a single point in time. The result is in Prometheus format.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.observatory_v1_query_response import ObservatoryV1QueryResponse
from vpcloud_client.models.query_request import QueryRequest
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID and VPCLOUD_CLIENT_SECRET (or ~/.voltagepark/credentials); no region needed.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.MetricsAPI(api_client)
    query_request = vpcloud_client.QueryRequest(query='count(up)') # QueryRequest | 

    try:
        # Run an instant PromQL query across your organization
        api_response = api_instance.query_org_metrics(query_request)
        print("The response of MetricsAPI->query_org_metrics:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling MetricsAPI->query_org_metrics: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **query_request** | [**QueryRequest**](QueryRequest.md)|  | 

### Return type

[**ObservatoryV1QueryResponse**](ObservatoryV1QueryResponse.md)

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

# **query_org_metrics_range**
> ObservatoryV1QueryRangeResponse query_org_metrics_range(query_range_request)

Run a range PromQL query across your organization

Evaluates a PromQL query over all of your organization's metrics across a time range, at a fixed step. The result is in Prometheus format.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import datetime
import vpcloud_client
from vpcloud_client.models.observatory_v1_query_range_response import ObservatoryV1QueryRangeResponse
from vpcloud_client.models.query_range_request import QueryRangeRequest
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID and VPCLOUD_CLIENT_SECRET (or ~/.voltagepark/credentials); no region needed.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.MetricsAPI(api_client)
    now = datetime.datetime.now(datetime.timezone.utc)
    query_range_request = vpcloud_client.QueryRangeRequest(query='count(up)', start=now - datetime.timedelta(hours=1), end=now, step='60s') # QueryRangeRequest | 

    try:
        # Run a range PromQL query across your organization
        api_response = api_instance.query_org_metrics_range(query_range_request)
        print("The response of MetricsAPI->query_org_metrics_range:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling MetricsAPI->query_org_metrics_range: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **query_range_request** | [**QueryRangeRequest**](QueryRangeRequest.md)|  | 

### Return type

[**ObservatoryV1QueryRangeResponse**](ObservatoryV1QueryRangeResponse.md)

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

