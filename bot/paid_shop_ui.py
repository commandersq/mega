"""Paid shop disabled in Peyk destination."""
from __future__ import annotations
import logging
log = logging.getLogger(__name__)

async def handle_pshop_callback(*args, **kwargs):
    return False

async def handle_pshop_pending(*args, **kwargs):
    return False
