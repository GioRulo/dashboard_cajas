{pkgs}: {
  deps = [
    pkgs.openssl
    pkgs.gcc-unwrapped
    pkgs.krb5
    pkgs.unixODBC
  ];
}
