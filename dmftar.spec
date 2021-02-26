#
#	dmftar.spec
#	Copyright 2014 SURFsara B.V.
#
#   Licensed under the Apache License, Version 2.0 (the "License");
#   you may not use this file except in compliance with the License.
#   You may obtain a copy of the License at
#
#       http://www.apache.org/licenses/LICENSE-2.0
#
#   Unless required by applicable law or agreed to in writing, software
#   distributed under the License is distributed on an "AS IS" BASIS,
#   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#   See the License for the specific language governing permissions and
#   limitations under the License.
#

Summary: dmftar DMF aware tar utility
Name: dmftar
Version: %{my_version}
Release: %{my_release}
License: SURFsara
Group: Development/Libraries
BuildRoot: %{_tmppath}/%{name}-%{version}-%{release}-buildroot
Prefix: %{_prefix}
BuildArch: noarch
Vendor: SURFsara Data Services <helpdesk@surfsara.nl>
Url: http://www.surfsara.nl
AutoReqProv: no
# absolute mess here because .spec is not really cross platform
%if 0%{?suse_version}
BuildRequires: python3, bash, rpmbuild
PreReq: python3, bash
%else
BuildRequires: python36, bash, rpm-build
%endif

%description
dmftar creates and extracts data archives.
A dmftar archive may consists of multiple tar volumes.
Each volume is checksummed to validate its integrity.
dmftar is DMF aware, meaning that it takes into account the tape subsystem,
and will invoke the dmget/dmput utilities if found on the system.
The scp file transfer command is used when working with remote archives.
dmftar relies on GNU tar for its multi-volume feature.


%prep
###%setup -n dmftar-%{version}

%build
###python3 setup.py build

%install
cd %{_sourcedir}
rm -f %{_sourcedir}/INSTALLED_FILES %{_sourcedir}/MANIFEST
rm -rf %{buildroot}
python3 setup.py install -O1 --root=%{buildroot} --prefix=%{_prefix} --record=%{_sourcedir}/INSTALLED_FILES

%clean
rm -f %{_sourcedir}/INSTALLED_FILES %{_sourcedir}/MANIFEST
rm -rf %{buildroot}

%files -f %{_sourcedir}/INSTALLED_FILES
%defattr(-,root,root)

%changelog

