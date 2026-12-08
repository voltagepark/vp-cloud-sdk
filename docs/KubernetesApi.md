# vpcloud_client.KubernetesApi

All URIs are relative to your region's API endpoint, for example *https://api.iad1.voltagepark.com*. Set `Configuration(region=...)` or `VPCLOUD_REGION` to pick it.

Method | HTTP request | Description
------------- | ------------- | -------------
[**cordon_customer_mks2_worker_node**](KubernetesApi.md#cordon_customer_mks2_worker_node) | **POST** /v1/fleets/{fleetId}/kubernetes-v2/nodes/{nodeId}/cordon | Cordon a managed Kubernetes worker node
[**drain_customer_mks2_worker_node**](KubernetesApi.md#drain_customer_mks2_worker_node) | **POST** /v1/fleets/{fleetId}/kubernetes-v2/nodes/{nodeId}/drain | Drain a managed Kubernetes worker node
[**get_customer_mks2_cluster_health**](KubernetesApi.md#get_customer_mks2_cluster_health) | **GET** /v1/fleets/{fleetId}/kubernetes-v2/health | Get managed Kubernetes cluster health
[**get_customer_mks2_kubeconfig**](KubernetesApi.md#get_customer_mks2_kubeconfig) | **GET** /v1/fleets/{fleetId}/kubernetes-v2/kubeconfig | Download customer managed Kubernetes kubeconfig
[**get_customer_mks2_worker_node**](KubernetesApi.md#get_customer_mks2_worker_node) | **GET** /v1/fleets/{fleetId}/kubernetes-v2/nodes/{nodeId} | Get managed Kubernetes worker node detail
[**uncordon_customer_mks2_worker_node**](KubernetesApi.md#uncordon_customer_mks2_worker_node) | **POST** /v1/fleets/{fleetId}/kubernetes-v2/nodes/{nodeId}/uncordon | Uncordon a managed Kubernetes worker node


# **cordon_customer_mks2_worker_node**
> Mks2CordonNodeResponse cordon_customer_mks2_worker_node(fleet_id, node_id, idempotency_key=idempotency_key)

Cordon a managed Kubernetes worker node

Marks the node unschedulable so the scheduler stops placing new pods on it. Existing pods are left running (use drain to evict them). The fleet must belong to the caller's organization. The node must be joined to the cluster; otherwise the request is rejected with 400. Idempotency: pass `Idempotency-Key` to make this safely retryable.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.mks2_cordon_node_response import Mks2CordonNodeResponse
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.KubernetesApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    node_id = 'node_id_example' # str | Managed Kubernetes worker-node identifier (registry id)
    idempotency_key = '123e4567-e89b-12d3-a456-426614174000' # str | Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. (optional)

    try:
        # Cordon a managed Kubernetes worker node
        api_response = api_instance.cordon_customer_mks2_worker_node(fleet_id, node_id, idempotency_key=idempotency_key)
        print("The response of KubernetesApi->cordon_customer_mks2_worker_node:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling KubernetesApi->cordon_customer_mks2_worker_node: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **node_id** | **str**| Managed Kubernetes worker-node identifier (registry id) | 
 **idempotency_key** | **str**| Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. | [optional] 

### Return type

[**Mks2CordonNodeResponse**](Mks2CordonNodeResponse.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Node cordoned (marked unschedulable) |  -  |
**400** | Fleet exists but is not Kubernetes-backed, the node is not part of the fleet, or the Kubernetes control plane rejected the request (e.g. the node has not joined the cluster yet) |  -  |
**401** | Missing or invalid authentication |  -  |
**404** | Fleet not found in caller&#39;s org, or the Kubernetes control plane has no cluster / no such node |  -  |
**500** | Internal failure before the upstream call |  -  |
**502** | The Kubernetes control plane returned 5xx |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **drain_customer_mks2_worker_node**
> Mks2DrainNodeResponse drain_customer_mks2_worker_node(fleet_id, node_id, idempotency_key=idempotency_key, mks2_drain_node_request=mks2_drain_node_request)

Drain a managed Kubernetes worker node

Cordons the node and then evicts its pods (respecting PodDisruptionBudgets). The fleet must belong to the caller's organization. The node must be joined to the cluster; otherwise the request is rejected with 400, or 409 if the cluster is currently restoring or deleting. The request body is optional; omit it to use the defaults. Idempotency: pass `Idempotency-Key` to make this safely retryable.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.mks2_drain_node_request import Mks2DrainNodeRequest
from vpcloud_client.models.mks2_drain_node_response import Mks2DrainNodeResponse
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.KubernetesApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    node_id = 'node_id_example' # str | Managed Kubernetes worker-node identifier (registry id)
    idempotency_key = '123e4567-e89b-12d3-a456-426614174000' # str | Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. (optional)
    mks2_drain_node_request = vpcloud_client.Mks2DrainNodeRequest() # Mks2DrainNodeRequest |  (optional)

    try:
        # Drain a managed Kubernetes worker node
        api_response = api_instance.drain_customer_mks2_worker_node(fleet_id, node_id, idempotency_key=idempotency_key, mks2_drain_node_request=mks2_drain_node_request)
        print("The response of KubernetesApi->drain_customer_mks2_worker_node:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling KubernetesApi->drain_customer_mks2_worker_node: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **node_id** | **str**| Managed Kubernetes worker-node identifier (registry id) | 
 **idempotency_key** | **str**| Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. | [optional] 
 **mks2_drain_node_request** | [**Mks2DrainNodeRequest**](Mks2DrainNodeRequest.md)|  | [optional] 

### Return type

[**Mks2DrainNodeResponse**](Mks2DrainNodeResponse.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: application/json
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**202** | Drain initiated (pods evicted) |  -  |
**400** | Fleet does not have a Kubernetes cluster, the node is not a member of the fleet, the request body is malformed, or the node has not joined the cluster |  -  |
**401** | Missing or invalid authentication |  -  |
**404** | Fleet not found in the caller&#39;s org, or the cluster or node was not found |  -  |
**409** | The cluster is currently restoring or deleting |  -  |
**500** | Internal server error |  -  |
**502** | Upstream service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **get_customer_mks2_cluster_health**
> Mks2ClusterHealth get_customer_mks2_cluster_health(fleet_id)

Get managed Kubernetes cluster health

Returns the current health status of the managed Kubernetes cluster bound to the fleet: top-level health, control-plane component health, per-worker-node health, networking (Cilium) health, and API-server-to-worker connectivity status. The fleet must belong to the caller's organization. Reads are live (not cached). Returns 404 when the cluster has no health snapshot yet, 502 when the health service reports a server error, and 500 when the health service cannot be reached.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.mks2_cluster_health import Mks2ClusterHealth
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.KubernetesApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier

    try:
        # Get managed Kubernetes cluster health
        api_response = api_instance.get_customer_mks2_cluster_health(fleet_id)
        print("The response of KubernetesApi->get_customer_mks2_cluster_health:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling KubernetesApi->get_customer_mks2_cluster_health: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 

### Return type

[**Mks2ClusterHealth**](Mks2ClusterHealth.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Success - returns cluster health |  -  |
**400** | Fleet exists but is not Kubernetes-backed, or the Kubernetes control plane rejected the request as malformed |  -  |
**401** | Missing or invalid authentication |  -  |
**404** | Fleet not found in caller&#39;s org, or the Kubernetes control plane has no health snapshot for the cluster yet |  -  |
**500** | Internal failure before the upstream call (network unreachable, configuration, etc.) |  -  |
**502** | The Kubernetes control plane returned 5xx |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **get_customer_mks2_kubeconfig**
> KubeconfigV2Response get_customer_mks2_kubeconfig(fleet_id)

Download customer managed Kubernetes kubeconfig

Returns a customer-role kubeconfig for the managed Kubernetes cluster bound to the fleet. The credential is time-limited; clients should refetch before expiresAt. The fleet must belong to the caller's organization.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.kubeconfig_v2_response import KubeconfigV2Response
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.KubernetesApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier

    try:
        # Download customer managed Kubernetes kubeconfig
        api_response = api_instance.get_customer_mks2_kubeconfig(fleet_id)
        print("The response of KubernetesApi->get_customer_mks2_kubeconfig:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling KubernetesApi->get_customer_mks2_kubeconfig: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 

### Return type

[**KubeconfigV2Response**](KubeconfigV2Response.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Success - returns a customer-role kubeconfig |  -  |
**400** | Fleet exists but is not Kubernetes-backed |  -  |
**401** | Missing or invalid authentication |  -  |
**404** | Fleet not found in caller&#39;s org |  -  |
**500** | The Kubernetes control plane error or internal failure |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **get_customer_mks2_worker_node**
> Mks2WorkerNodeDetail get_customer_mks2_worker_node(fleet_id, node_id)

Get managed Kubernetes worker node detail

Returns the full detail for a single worker node in the fleet's managed Kubernetes cluster, including Kubernetes conditions, GPU info, labels/annotations, and registration timestamps. The fleet must belong to the caller's organization. Unlike the list endpoint (joined-only), this resolves registered-but-not-yet-joined nodes by id.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.mks2_worker_node_detail import Mks2WorkerNodeDetail
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.KubernetesApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    node_id = 'node_id_example' # str | Managed Kubernetes worker-node identifier (registry id)

    try:
        # Get managed Kubernetes worker node detail
        api_response = api_instance.get_customer_mks2_worker_node(fleet_id, node_id)
        print("The response of KubernetesApi->get_customer_mks2_worker_node:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling KubernetesApi->get_customer_mks2_worker_node: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **node_id** | **str**| Managed Kubernetes worker-node identifier (registry id) | 

### Return type

[**Mks2WorkerNodeDetail**](Mks2WorkerNodeDetail.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Success - returns the worker-node detail |  -  |
**400** | Fleet exists but is not Kubernetes-backed, or the Kubernetes control plane rejected the request as malformed |  -  |
**401** | Missing or invalid authentication |  -  |
**404** | Fleet not found in caller&#39;s org, or the Kubernetes control plane has no cluster / no such node |  -  |
**500** | Internal failure before the upstream call (network unreachable, configuration, etc.) |  -  |
**502** | The Kubernetes control plane returned 5xx |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **uncordon_customer_mks2_worker_node**
> Mks2CordonNodeResponse uncordon_customer_mks2_worker_node(fleet_id, node_id, idempotency_key=idempotency_key)

Uncordon a managed Kubernetes worker node

Marks the node schedulable again (reverses cordon), allowing the scheduler to place new pods on it. The fleet must belong to the caller's organization. The node must be joined to the cluster; otherwise the request is rejected with 400. Idempotency: pass `Idempotency-Key` to make this safely retryable.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.mks2_cordon_node_response import Mks2CordonNodeResponse
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.KubernetesApi(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    node_id = 'node_id_example' # str | Managed Kubernetes worker-node identifier (registry id)
    idempotency_key = '123e4567-e89b-12d3-a456-426614174000' # str | Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. (optional)

    try:
        # Uncordon a managed Kubernetes worker node
        api_response = api_instance.uncordon_customer_mks2_worker_node(fleet_id, node_id, idempotency_key=idempotency_key)
        print("The response of KubernetesApi->uncordon_customer_mks2_worker_node:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling KubernetesApi->uncordon_customer_mks2_worker_node: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **node_id** | **str**| Managed Kubernetes worker-node identifier (registry id) | 
 **idempotency_key** | **str**| Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. | [optional] 

### Return type

[**Mks2CordonNodeResponse**](Mks2CordonNodeResponse.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Node uncordoned (marked schedulable) |  -  |
**400** | Fleet exists but is not Kubernetes-backed, the node is not part of the fleet, or the Kubernetes control plane rejected the request (e.g. the node has not joined the cluster yet) |  -  |
**401** | Missing or invalid authentication |  -  |
**404** | Fleet not found in caller&#39;s org, or the Kubernetes control plane has no cluster / no such node |  -  |
**500** | Internal failure before the upstream call |  -  |
**502** | The Kubernetes control plane returned 5xx |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

