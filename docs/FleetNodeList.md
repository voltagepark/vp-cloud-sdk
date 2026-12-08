# FleetNodeList

The fleet's GPU nodes, in the order they joined it, and its scale limits.

## Properties

Name | Type | Description | Notes
------------ | ------------- | ------------- | -------------
**instance_type** | **str** | Server-derived compute instance type. &#x60;mixed&#x60; means the nodes have different GPU models; &#x60;unknown&#x60; means the hardware could not be determined. | 
**replicas** | **int** | Number of replicas (deprecated: use nodes array instead) | [optional] 
**reserved_nodes** | **List[str]** | List of reserved node identifiers (deprecated: use nodes array instead) | [optional] 
**nodes** | [**List[FleetNode]**](FleetNode.md) | List of actual node details with IPs | [optional] 
**min_nodes** | **int** | The fewest nodes the fleet can be scaled down to. When absent, the fleet can be scaled down to one node. | [optional] 
**max_nodes** | **int** | The most nodes the fleet can be scaled up to. When absent, there is no maximum. | [optional] 

## Example

```python
from vpcloud_client.models.fleet_node_list import FleetNodeList

# a FleetNodeList as JSON, with the properties above, for example from an API response
json = "{}"
# create an instance of FleetNodeList from a JSON string
fleet_node_list_instance = FleetNodeList.from_json(json)
# print the JSON string representation of the object
print(fleet_node_list_instance.to_json())

# convert the object into a dict
fleet_node_list_dict = fleet_node_list_instance.to_dict()
# create an instance of FleetNodeList from a dict
fleet_node_list_from_dict = FleetNodeList.from_dict(fleet_node_list_dict)
```
[[Back to Model list]](../README.md#documentation-for-models) [[Back to API list]](../README.md#documentation-for-api-endpoints) [[Back to README]](../README.md)


