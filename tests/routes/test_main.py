"""Tests for main routes."""


class TestIndex:
    def test_index_renders_for_anonymous_user(self, client):
        response = client.get('/')
        assert response.status_code == 200
        assert b'inventorial' in response.data
        assert b'/login' in response.data

    def test_admin_nav_only_shown_to_admins(self, admin_client):
        assert b'href="/admin"' in admin_client.get('/', follow_redirects=True).data

    def test_admin_nav_hidden_from_regular_user(self, auth_client):
        assert b'href="/admin"' not in auth_client.get('/').data

    def test_inventory_user_lands_on_listings(self, inventory_client):
        assert inventory_client.get('/').location == '/listings'


class TestLoginRequired:
    def test_anonymous_user_redirected_to_login(self, client):
        response = client.get('/profile')
        assert response.status_code == 302
        assert '/login' in response.location
