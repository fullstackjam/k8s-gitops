{ pkgs }:
let
  inherit (pkgs) lib;
  talosctl = pkgs.callPackage ./talosctl.nix { };
  terraform = pkgs.callPackage ./terraform.nix { };
  docs = ps: [ ps.markdown ps.mkdocs ps.mkdocs-material ];
  operator = ps: docs ps ++ [ ps.bcrypt ps.pyyaml ps.jsonschema ];
  shell = packages: pkgs.mkShellNoCC {
    inherit packages;
    PYTHONNOUSERSITE = "1";
  };
in
{
  default = shell (with pkgs; [
    actionlint
    age
    ansible
    bash
    curl
    diffutils
    fluxcd
    git
    gnumake
    jq
    kubeconform
    kubectl
    kubernetes-helm
    openssh
    perl
    restic
    shellcheck
    sops
    talosctl
    terraform
    yq-go
    (python3.withPackages operator)
  ]);

  docs = shell [ pkgs.gnumake (pkgs.python3.withPackages docs) ];

  rehearsal = shell (with pkgs; [
    bash
    gnumake
    jq
    perl
    qemu
    talosctl
    xz
    (python3.withPackages (ps: [ ps.pyyaml ]))
  ] ++ lib.optionals stdenv.isLinux [ cdrkit ]);
}
