"""Regras de negocio. As rotas HTTP so traduzem pedido e resposta."""


class ServiceError(ValueError):
    """Pedido valido em forma, mas recusado pela regra de negocio."""

    status = 400


class NotFound(ServiceError):
    status = 404


class Conflict(ServiceError):
    status = 409
