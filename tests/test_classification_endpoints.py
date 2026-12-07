from app.main import create_app


def test_latest_classification_route_is_registered_and_documented() -> None:
    openapi = create_app().openapi()
    operation = openapi["paths"]["/api/v1/me/classifications/latest"]["get"]
    description = operation["description"]

    assert "packet acceptance only" in description
    assert "60-second windows" in description
    assert "100 Hz" in description
    assert "null" in description
    assert operation["security"]
