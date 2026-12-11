"""SINACOR forms of listed B3 equity and ETF option series."""
import re


OPTION_SYMBOL = re.compile(r'\b[A-Z][A-Z0-9]{3}[A-X][0-9]{1,3}(?:[A-Z][1-5])?\b')
