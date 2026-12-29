{ lib, stdenvNoCC, fetchurl, unzip }:
let
  inherit (stdenvNoCC) hostPlatform;
  os = if hostPlatform.isDarwin then "darwin" else "linux";
  arch = if hostPlatform.isAarch64 then "arm64" else "amd64";
  # HashiCorp release checksums for the CLI used by the COS backend.
  hashes = {
    aarch64-darwin = "132e740024635494900e561014cf4d111a66c6454fcd548dee5cc4cf873ee52f";
    x86_64-darwin = "16efdfb151b49a65fd9b47e30577a6a7012e6edabd2a034445fe7ddf74733ffb";
    aarch64-linux = "7dbd03721e8f933ba0426fc292d7a6549a61c0cb1c7c821729f6982c7bce4b05";
    x86_64-linux = "ac21c2b9dcd115711f540cbd27ead0596bb4288a917cb56dfa9b25edb3eb6280";
  };
in
stdenvNoCC.mkDerivation rec {
  pname = "terraform";
  version = "1.14.5";
  src = fetchurl {
    url = "https://releases.hashicorp.com/terraform/${version}/terraform_${version}_${os}_${arch}.zip";
    sha256 = hashes.${hostPlatform.system};
  };
  nativeBuildInputs = [ unzip ];
  dontUnpack = true;
  dontFixup = true;
  installPhase = ''
    unzip "$src" terraform
    install -Dm755 terraform "$out/bin/terraform"
  '';
  meta.license = lib.licenses.unfree;
}
