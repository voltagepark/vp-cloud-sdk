# vpcloud_client.StorageAPI

All URIs are relative to your region's API endpoint, for example *https://api.iad1.voltagepark.com*. Set `Configuration(region=...)` or `VPCLOUD_REGION` to pick it.

Method | HTTP request | Description
------------- | ------------- | -------------
[**add_storage_view**](StorageAPI.md#add_storage_view) | **POST** /v1/fleets/{fleetId}/storage/views | Add a VAST storage view
[**delete_storage_view**](StorageAPI.md#delete_storage_view) | **DELETE** /v1/fleets/{fleetId}/storage/views/{view} | Delete a VAST storage view
[**get_storage_view**](StorageAPI.md#get_storage_view) | **GET** /v1/fleets/{fleetId}/storage/views/{view} | Get a VAST storage view
[**list_storage_views**](StorageAPI.md#list_storage_views) | **GET** /v1/fleets/{fleetId}/storage/views | List VAST storage views
[**update_storage_view**](StorageAPI.md#update_storage_view) | **PATCH** /v1/fleets/{fleetId}/storage/views/{view} | Update a VAST storage view


# **add_storage_view**
> StorageView add_storage_view(fleet_id, add_storage_view_request, idempotency_key=idempotency_key)

Add a VAST storage view

Adds a new physical VAST storage view (mount point with size/quota) to the fleet, optionally triggering VAST provisioning. The fleet must belong to the caller's organization. Returns 202 with the freshly-added view carrying `state: "provisioning"`; callers should poll `GET /v1/fleets/{fleetId}/storage/views/{view}` until `state == "active"` to confirm provisioning completion.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.add_storage_view_request import AddStorageViewRequest
from vpcloud_client.models.storage_view import StorageView
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.StorageAPI(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    add_storage_view_request = vpcloud_client.AddStorageViewRequest() # AddStorageViewRequest | 
    idempotency_key = '123e4567-e89b-12d3-a456-426614174000' # str | Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. (optional)

    try:
        # Add a VAST storage view
        api_response = api_instance.add_storage_view(fleet_id, add_storage_view_request, idempotency_key=idempotency_key)
        print("The response of StorageAPI->add_storage_view:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling StorageAPI->add_storage_view: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **add_storage_view_request** | [**AddStorageViewRequest**](AddStorageViewRequest.md)|  | 
 **idempotency_key** | **str**| Unique key that makes retrying this request safe: a retry with the same key returns the first response instead of running the request again. Optional, but strongly recommended. Use a new UUID v4 for each operation, up to 255 characters. Most responses are kept for 24 hours. See API conventions for conflicts, mismatched retries and errors. | [optional] 

### Return type

[**StorageView**](StorageView.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: application/json
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**202** | Storage view add accepted. |  -  |
**400** | Invalid fleet identifier or invalid request body |  -  |
**401** | Missing or invalid JWT |  -  |
**404** | Fleet not found (or not owned by the caller&#39;s org) |  -  |
**409** | A storage view with this mount point already exists |  -  |
**500** | Internal failure before the upstream call |  -  |
**502** | Upstream infrastructure service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **delete_storage_view**
> delete_storage_view(fleet_id, view)

Delete a VAST storage view

Deletes a single physical VAST storage view by mount point. The fleet must belong to the caller's organization.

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
    api_instance = vpcloud_client.StorageAPI(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    view = 'view_example' # str | Storage view identifier (mount point, without a leading slash).

    try:
        # Delete a VAST storage view
        api_instance.delete_storage_view(fleet_id, view)
    except Exception as e:
        print("Exception when calling StorageAPI->delete_storage_view: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **view** | **str**| Storage view identifier (mount point, without a leading slash). | 

### Return type

void (empty response body)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**204** | Storage view deleted. |  -  |
**400** | Invalid fleet identifier or invalid view path segment |  -  |
**401** | Missing or invalid JWT |  -  |
**404** | Fleet not found (or not owned by the caller&#39;s org), or storage view not found |  -  |
**500** | Internal failure before the upstream call |  -  |
**502** | Upstream infrastructure service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **get_storage_view**
> StorageView get_storage_view(fleet_id, view)

Get a VAST storage view

Returns a single physical VAST storage view by mount point. The fleet must belong to the caller's organization. The `state` field on the response is the source of truth for provisioning progress; poll this endpoint after a 202 from add/update until `state == "active"` (or `unhealthy` to fail fast).

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.storage_view import StorageView
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.StorageAPI(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    view = 'view_example' # str | Storage view identifier (mount point, without a leading slash).

    try:
        # Get a VAST storage view
        api_response = api_instance.get_storage_view(fleet_id, view)
        print("The response of StorageAPI->get_storage_view:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling StorageAPI->get_storage_view: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **view** | **str**| Storage view identifier (mount point, without a leading slash). | 

### Return type

[**StorageView**](StorageView.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | The storage view. |  -  |
**400** | Invalid fleet identifier or invalid view path segment |  -  |
**401** | Missing or invalid JWT |  -  |
**404** | Fleet not found (or not owned by the caller&#39;s org), or storage view not found |  -  |
**500** | Internal failure before the upstream call |  -  |
**502** | Upstream infrastructure service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **list_storage_views**
> StorageViewListResponse list_storage_views(fleet_id)

List VAST storage views

Lists the physical VAST storage views (mount points and their quotas) provisioned for the fleet. The fleet must belong to the caller's organization. Each returned view carries a `state` field; use it to confirm provisioning completion (poll until `state == "active"`). If the fleet exists but storage has not been materialized yet, returns 200 with `items: []` and `storagePending: true`.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.storage_view_list_response import StorageViewListResponse
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.StorageAPI(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier

    try:
        # List VAST storage views
        api_response = api_instance.list_storage_views(fleet_id)
        print("The response of StorageAPI->list_storage_views:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling StorageAPI->list_storage_views: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 

### Return type

[**StorageViewListResponse**](StorageViewListResponse.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Storage views for the fleet. When the fleet exists but storage has not been materialized yet, &#x60;items&#x60; is empty and &#x60;storagePending&#x60; is true. |  -  |
**400** | The fleet&#39;s storage configuration is invalid. Contact support. |  -  |
**401** | Missing or invalid JWT |  -  |
**404** | Fleet not found (or not owned by the caller&#39;s org) |  -  |
**500** | Internal failure before the upstream call |  -  |
**502** | Upstream infrastructure service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

# **update_storage_view**
> StorageView update_storage_view(fleet_id, view, update_storage_view_request)

Update a VAST storage view

Updates the size/quota of a single physical VAST storage view by mount point. The fleet must belong to the caller's organization. Returns 202 with the post-update view state.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.storage_view import StorageView
from vpcloud_client.models.update_storage_view_request import UpdateStorageViewRequest
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.StorageAPI(api_client)
    fleet_id = 'fleet_id_example' # str | Fleet identifier
    view = 'view_example' # str | Storage view identifier (mount point, without a leading slash).
    update_storage_view_request = vpcloud_client.UpdateStorageViewRequest() # UpdateStorageViewRequest | 

    try:
        # Update a VAST storage view
        api_response = api_instance.update_storage_view(fleet_id, view, update_storage_view_request)
        print("The response of StorageAPI->update_storage_view:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling StorageAPI->update_storage_view: %s\n" % e)
```



### Parameters


Name | Type | Description  | Notes
------------- | ------------- | ------------- | -------------
 **fleet_id** | **str**| Fleet identifier | 
 **view** | **str**| Storage view identifier (mount point, without a leading slash). | 
 **update_storage_view_request** | [**UpdateStorageViewRequest**](UpdateStorageViewRequest.md)|  | 

### Return type

[**StorageView**](StorageView.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: application/json
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**202** | Storage view update accepted. |  -  |
**400** | Invalid fleet identifier, invalid view path segment, or invalid request body |  -  |
**401** | Missing or invalid JWT |  -  |
**404** | Fleet not found (or not owned by the caller&#39;s org), or storage view not found |  -  |
**500** | Internal failure before the upstream call |  -  |
**502** | Upstream infrastructure service returned an error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

