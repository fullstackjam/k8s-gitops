{ lib, stdenvNoCC, fetchurl, runCommand }:
let
  inherit (stdenvNoCC) hostPlatform;
  os = if hostPlatform.isDarwin then "darwin" else "linux";
  arch = if hostPlatform.isAarch64 then "arm64" else "amd64";
  client = "talosctl-${os}-${arch}";
  lineFor = path: fragment:
    lib.findSingle (lib.hasInfix fragment) (throw "Missing ${fragment}") (throw "Duplicate ${fragment}")
      (lib.splitString "\n" (builtins.readFile path));
  artifact = lineFor ../infrastructure/proxmox/rebuild/artifacts.tsv " talosctl ";
  linuxUrl = lib.last (lib.splitString " " artifact);
  checksum = lineFor ../infrastructure/talos/cli.sha256 client;
  binary = fetchurl {
    url = (lib.removeSuffix "talosctl-linux-amd64" linuxUrl) + client;
    sha256 = lib.head (lib.splitString " " checksum);
  };
in
runCommand client { } ''
  install -Dm755 ${binary} "$out/bin/talosctl"
''
