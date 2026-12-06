"""Source-record identities used only by reviewed evidence, never runtime classification."""

GENERATED_PLUGINS = frozenset({'dyndolod.esm', 'dyndolod.esp', 'occlusion.esp'})


def source_projection(content, sources):
    def evidence(value):
        if isinstance(value, dict):
            result = {key: evidence(item) for key, item in value.items()}
            if 'id' in value and 'winner' in value and value['id'] in sources:
                source = sources[value['id']] or {}
                for field in ('winner', 'provider', 'record_sha256'):
                    result.pop(field, None)
                    if field in source:
                        result[field] = source[field]
            return result
        if isinstance(value, list):
            return [evidence(item) for item in value]
        return value

    record = content['record']
    return {**content, 'record': sources.get(record.get('id'), record) or {},
            'related_records': {key: sources.get(key, value) for key, value in content['related_records'].items()},
            'evidence': evidence(content['evidence'])}
