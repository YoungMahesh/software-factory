"""Direct issue detail reads for the Factory Dashboard issue page."""

from ._models import IssueDetail, IssueDependency
from ._routes import create_router
from ._service import IssueWorkspaceService

__all__ = [
    "IssueDetail",
    "IssueDependency",
    "IssueWorkspaceService",
    "create_router",
]
