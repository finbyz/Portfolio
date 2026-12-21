from setuptools import setup, find_packages

with open("requirements.txt") as f:
	install_requires = f.read().strip().split("\n")

# get version from __version__ variable in portfolio/__init__.py
from portfolio import __version__ as version

setup(
	name="portfolio",
	version=version,
	description="Investment Portfolio for ERPNext",
	author="FinByz Tech Pvt. Ltd.",
	author_email="info@finbyz.tech",
	packages=find_packages(),
	zip_safe=False,
	include_package_data=True,
	install_requires=install_requires
)
