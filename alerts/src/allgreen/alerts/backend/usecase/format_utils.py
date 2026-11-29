def format_dict(data_dict, indent=0, max_in_list=1):
    lines = []
    for key, value in data_dict.items():
        if isinstance(value, dict):
            lines.append(f"{'  ' * indent} ▶ *{key}*:")
            lines.extend(format_dict(value, indent + 1))
        elif isinstance(value, list):
            lines.append(f"{'  ' * indent} ▶ *{key}*:")
            for i, item in enumerate(value, 1):
                lines.append(f"{'  ' * (indent + 1)}{i}. {item}")
                if i > max_in_list:
                    break
        else:
            lines.append(f"{'  ' * indent}• *{key}*: `{value}`")
    return lines
