from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Default 20 per page; clients may ask for fewer or more with ?page_size= (max 100)."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
