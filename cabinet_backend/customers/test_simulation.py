from django.test import SimpleTestCase, override_settings


class BrowserPreflightTests(SimpleTestCase):
    @override_settings(CORS_ALLOWED_ORIGINS=['http://localhost:18080'])
    def test_browser_preflight_accepts_idempotency_and_default_headers(self):
        from corsheaders.middleware import CorsMiddleware
        from django.http import HttpResponse
        from django.test import RequestFactory
        request=RequestFactory().options('/api/prescriptions/', HTTP_ORIGIN='http://localhost:18080',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='authorization,content-type,idempotency-key')
        response=CorsMiddleware(lambda request:HttpResponse())(request)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response['Access-Control-Allow-Origin'],'http://localhost:18080')
        allowed={header.strip() for header in response['Access-Control-Allow-Headers'].split(',')}
        self.assertTrue({'authorization','content-type','idempotency-key'} <= allowed)
