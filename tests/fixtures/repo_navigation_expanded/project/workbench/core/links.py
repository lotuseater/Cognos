def node_target(node):
    """Nodes are kind='alias', to=name or kind='value', value=any scalar."""
    return node['to'] if node['kind'] == 'alias' else None

def link_reply(status, name, hops, node=None):
    """Only status='resolved' includes the terminal node's value."""
    return {'status': status, 'name': name, 'hops': hops,
            'value': node['value'] if status == 'resolved' else None}
