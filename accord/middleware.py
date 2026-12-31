from django.conf import settings
from django.utils.cache import add_never_cache_headers, patch_vary_headers


def source_link(request):
    return {"source_url": settings.SOURCE_URL}


def private_pages(get_response):
    def wrapped(request):
        response = get_response(request)
        add_never_cache_headers(response)
        patch_vary_headers(response, ["HX-Target"])
        if settings.SOURCE_URL:
            response.headers["Link"] = f'<{settings.SOURCE_URL}>; rel="source"'
        return response
    return wrapped
