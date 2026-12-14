# ObservatoryV1ListMetricNamesResponse


## Properties

Name | Type | Description | Notes
------------ | ------------- | ------------- | -------------
**names** | **List[str]** | Organization-wide metric names, in alphabetical order. | [optional] 

## Example

```python
from vpcloud_client.models.observatory_v1_list_metric_names_response import ObservatoryV1ListMetricNamesResponse

# a ObservatoryV1ListMetricNamesResponse as JSON, with the properties above, for example from an API response
json = "{}"
# create an instance of ObservatoryV1ListMetricNamesResponse from a JSON string
observatory_v1_list_metric_names_response_instance = ObservatoryV1ListMetricNamesResponse.from_json(json)
# print the JSON string representation of the object
print(observatory_v1_list_metric_names_response_instance.to_json())

# convert the object into a dict
observatory_v1_list_metric_names_response_dict = observatory_v1_list_metric_names_response_instance.to_dict()
# create an instance of ObservatoryV1ListMetricNamesResponse from a dict
observatory_v1_list_metric_names_response_from_dict = ObservatoryV1ListMetricNamesResponse.from_dict(observatory_v1_list_metric_names_response_dict)
```
[[Back to Model list]](../README.md#documentation-for-models) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to README]](../README.md)


