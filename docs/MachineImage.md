# MachineImage

A machine image a fleet can boot, with the facts the API reads from its name.

## Properties

Name | Type | Description | Notes
------------ | ------------- | ------------- | -------------
**name** | **str** | Image name. Send this as bootstrap.machineImage when creating a fleet. | 
**profile** | **str** | Cuda images ship an NVIDIA driver and CUDA; nocuda images ship neither. | 
**k8s_compatible** | **bool** | Whether the image can be used for Managed Kubernetes and Managed Slurm. True for nocuda images, because the cluster installs its own NVIDIA driver. | 
**newest** | **bool** | True for the most recently built image with the same profile and arch among the images returned. Use it to pick a default. | 
**arch** | **str** | CPU architecture the image is built for. | 
**ubuntu** | **str** | Ubuntu release. | 
**kernel** | **str** | Kernel version. | 
**cuda** | **str** | CUDA version. Empty for nocuda images. | [optional] 
**nvidia_driver** | **str** | NVIDIA driver version. Empty for nocuda images. | [optional] 

## Example

```python
from vpcloud_client.models.machine_image import MachineImage

# a MachineImage as JSON, with the properties above, for example from an API response
json = "{}"
# create an instance of MachineImage from a JSON string
machine_image_instance = MachineImage.from_json(json)
# print the JSON string representation of the object
print(machine_image_instance.to_json())

# convert the object into a dict
machine_image_dict = machine_image_instance.to_dict()
# create an instance of MachineImage from a dict
machine_image_from_dict = MachineImage.from_dict(machine_image_dict)
```
[[Back to Model list]](../README.md#documentation-for-models) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to README]](../README.md)


