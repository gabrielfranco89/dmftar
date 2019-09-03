Summary: dmftar DMF aware tar utility
Name: dmftar
Version: %{version}
Release: %{release}
License: SURFsara
Group: Development/Libraries
BuildRoot: %{_tmppath}/%{name}-%{version}-%{release}-buildroot
Prefix: %{_prefix}
BuildArch: noarch
Vendor: SURFsara Data Services <helpdesk@surfsara.nl>
Url: http://www.surfsara.nl
AutoReqProv: no
# if-platform ... because RPM .spec sucks
%if 0%{?suse_version}
# can not do a proper check for python3 >= 3.6 here ...
# because RPM .spec sucks
BuildRequires: python3, bash, rpmbuild
%else
BuildRequires: python3, bash, rpm-build
%endif
PreReq: python3, bash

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

