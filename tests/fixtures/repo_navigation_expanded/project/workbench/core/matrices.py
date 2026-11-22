def matrix_axes(axes):
    """Axes retain mapping insertion order; copy each ordered list of string values."""
    return [(name, list(values)) for name, values in axes.items()]

def excluded_config(config, rules):
    """A rule excludes a config if every key/value matches; an empty rule matches all.

    A rule containing a key absent from the config does not match.
    """
    return any(all(key in config and config[key] == value for key, value in rule.items())
               for rule in rules)

def matrix_case(config):
    """Preserve parameter order; the empty configuration is labelled 'default'."""
    return {'parameters': dict(config),
            'label': ';'.join(key + '=' + value for key, value in config.items()) or 'default'}
