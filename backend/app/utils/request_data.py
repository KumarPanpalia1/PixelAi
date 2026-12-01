from flask import jsonify, request


def json_object():
    if not request.is_json:
        return None, (jsonify({"error": "Content-Type must be application/json."}), 415)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, (jsonify({"error": "Request body must be a JSON object."}), 400)
    return data, None
