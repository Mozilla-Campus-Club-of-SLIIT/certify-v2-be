from unittest.mock import MagicMock, patch

from services.database import get_all_certificates, get_all_templates


def _fake_client(rows):
    """Supabase client whose query builder records calls and returns `rows`."""
    query = MagicMock()
    for method in ("select", "eq", "order"):
        getattr(query, method).return_value = query
    query.execute.return_value = MagicMock(data=rows)
    client = MagicMock()
    client.table.return_value = query
    return client, query


@patch("services.database.get_supabase_client")
def test_get_all_templates_returns_display_fields_newest_first(mock_get_client):
    client, query = _fake_client([{"id": 1}])
    mock_get_client.return_value = client

    assert get_all_templates() == [{"id": 1}]

    columns = query.select.call_args.args[0]
    for field in ("template_for", "font_size", "font_color", "name_x_pos", "name_y_pos", "url"):
        assert field in columns
    query.order.assert_called_once_with("created_at", desc=True)


@patch("services.database.get_supabase_client")
def test_get_all_certificates_includes_event_fields_newest_first(mock_get_client):
    client, query = _fake_client([{"certificate_id": "ABC"}])
    mock_get_client.return_value = client

    assert get_all_certificates(template_id=2, recipient_email="a@b.com") == [{"certificate_id": "ABC"}]

    columns = query.select.call_args.args[0]
    for field in ("event_name", "event_date", "course_name", "revoked", "revoke_reason"):
        assert field in columns
    query.eq.assert_any_call("template_id", 2)
    query.eq.assert_any_call("recipient_email", "a@b.com")
    query.order.assert_called_once_with("created_at", desc=True)


@patch("services.database.get_supabase_client")
def test_get_all_certificates_empty(mock_get_client):
    client, _ = _fake_client([])
    mock_get_client.return_value = client
    assert get_all_certificates() == []
