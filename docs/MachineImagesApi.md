# vpcloud_client.MachineImagesApi

All URIs are relative to your region's API endpoint, for example *https://api.iad1.voltagepark.com*. Set `Configuration(region=...)` or `VPCLOUD_REGION` to pick it.

Method | HTTP request | Description
------------- | ------------- | -------------
[**list_machine_images**](MachineImagesApi.md#list_machine_images) | **GET** /v1/machine-images | List bootable machine images


# **list_machine_images**
> List[MachineImage] list_machine_images()

List bootable machine images

Lists the machine images a fleet can boot in this region, newest build first. Only the newest build of each image family is returned. Send an image's name as bootstrap.machineImage when creating a fleet; k8sCompatible says whether it can run Managed Kubernetes or Managed Slurm.

### Example

* Bearer (JWT) Authentication (bearerAuth):

```python
import vpcloud_client
from vpcloud_client.models.machine_image import MachineImage
from vpcloud_client.rest import ApiException
from pprint import pprint

# Reads VPCLOUD_CLIENT_ID, VPCLOUD_CLIENT_SECRET, and VPCLOUD_REGION (sea1, iad1, dfw2 or ord1) from env or ~/.voltagepark/credentials.
configuration = vpcloud_client.Configuration()

# Enter a context with an instance of the API client
with vpcloud_client.ApiClient(configuration) as api_client:
    # Create an instance of the API class
    api_instance = vpcloud_client.MachineImagesApi(api_client)

    try:
        # List bootable machine images
        api_response = api_instance.list_machine_images()
        print("The response of MachineImagesApi->list_machine_images:\n")
        pprint(api_response)
    except Exception as e:
        print("Exception when calling MachineImagesApi->list_machine_images: %s\n" % e)
```



### Parameters

This endpoint does not need any parameter.

### Return type

[**List[MachineImage]**](MachineImage.md)

### Authorization

[bearerAuth](../README.md#bearerAuth)

### HTTP request headers

 - **Content-Type**: Not defined
 - **Accept**: application/json

### HTTP response details

| Status code | Description | Response headers |
|-------------|-------------|------------------|
**200** | Machine images retrieved successfully |  -  |
**401** | Authentication required |  -  |
**403** | Missing permission to list machine images |  -  |
**500** | Internal server error |  -  |

[[Back to top]](#) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to Model list]](../README.md#documentation-for-models) [[Back to README]](../README.md)

