#
#	dmftar.spec
#	Copyright 2014 SURFsara B.V.
#	Copyright 2021 SURF bv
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
Version: %{tag_version}
Release: %{tag_release}
License: ASL 2.0
Group: Development/Libraries
BuildRoot: %{_tmppath}/%{name}-%{version}-%{release}-buildroot
Prefix: %{_prefix}
BuildArch: noarch
Vendor: SURF Data Preservation Services <helpdesk@surf.nl>
Url: %{project_url}
Packager: %{user_name} <%{user_email}>
AutoReqProv: no
BuildRequires: %{python_pkg}, %{python_pkg}-pip, bash, tar, sed, rpm-build
%if 0%{?rhel}
PreReq: %{python_pkg}, bash, tar, openssh, openssh-clients
%else
PreReq: %{python_pkg}, bash, tar, openssh
%endif
Recommends: %{python_pkg}-xxhash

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
rm -f %{_sourcedir}/INSTALLED_FILES %{_sourcedir}/MANIFEST
%{python_cmd} -m venv %{_tmppath}/rpmbuild-dmftar-venv
source %{_tmppath}/rpmbuild-dmftar-venv/bin/activate
pip3 install -r %{_sourcedir}/requirements.txt
cd %{_sourcedir}
# debug this ... what is the current status?
git status
flit build
deactivate

%install
cd %{_sourcedir}
rm -f %{_sourcedir}/INSTALLED_FILES %{_sourcedir}/MANIFEST
rm -rf %{buildroot}
mkdir -p %{buildroot}
pip install --root %{buildroot} .
( cd %{buildroot} && find . -type f |sed "s?^.??" ) >INSTALLED_FILES

%clean
rm -f %{_sourcedir}/INSTALLED_FILES %{_sourcedir}/MANIFEST
rm -rf %{buildroot}

%files -f %{_sourcedir}/INSTALLED_FILES
%defattr(-,root,root)

%changelog
