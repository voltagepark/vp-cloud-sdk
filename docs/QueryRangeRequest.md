# QueryRangeRequest


## Properties

Name | Type | Description | Notes
------------ | ------------- | ------------- | -------------
**end** | **datetime** |  | [required]
**query** | **str** | PromQL, evaluated as sent. | [required]
**start** | **datetime** |  | [required]
**step** | **str** |  | [required]

## Example

```python
from vpcloud_client.models.query_range_request import QueryRangeRequest

json = '{"query": "up", "start": "2026-01-01T00:00:00Z", "end": "2026-01-01T01:00:00Z", "step": "60s"}'
# create an instance of QueryRangeRequest from a JSON string
query_range_request_instance = QueryRangeRequest.from_json(json)
# print the JSON string representation of the object
print(query_range_request_instance.to_json())

# convert the object into a dict
query_range_request_dict = query_range_request_instance.to_dict()
# create an instance of QueryRangeRequest from a dict
query_range_request_from_dict = QueryRangeRequest.from_dict(query_range_request_dict)
```
[[Back to Model list]](../README.md#documentation-for-models) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to README]](../README.md)


