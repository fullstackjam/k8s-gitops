{
  description = "k8s-gitops development and recovery tools";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/505a3d0ea1cff0c36bfe65abd7497257969d9071";

  outputs =
    { nixpkgs, ... }:
    let
      inherit (nixpkgs) lib;
      systems = [
        "aarch64-darwin"
        "x86_64-darwin"
        "aarch64-linux"
        "x86_64-linux"
      ];
      forSystems = lib.genAttrs systems;
      packagesFor = system: import nixpkgs {
        inherit system;
        config.allowUnfreePredicate = p: lib.getName p == "terraform";
      };
    in
    {
      devShells = forSystems (
        system:
        let
          pkgs = packagesFor system;
          talosctl = pkgs.callPackage ./nix/talosctl.nix { };
          terraform = pkgs.callPackage ./nix/terraform.nix { };
        in
        {
          default = pkgs.mkShellNoCC {
            PYTHONNOUSERSITE = "1";
            packages = with pkgs; [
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
              qemu
              restic
              shellcheck
              sops
              talosctl
              terraform
              xz
              yq-go
              (python3.withPackages (ps: [
                ps.bcrypt
                ps.jsonschema
                ps.markdown
                ps.mkdocs
                ps.mkdocs-material
                ps.pyyaml
              ]))
            ] ++ lib.optionals stdenv.isLinux [ cdrkit ];
          };
        }
      );
      formatter = forSystems (system: (packagesFor system).nixfmt);
    };
}
