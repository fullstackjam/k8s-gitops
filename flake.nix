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
      devShells = forSystems (system: import ./nix/shells.nix { pkgs = packagesFor system; });
      formatter = forSystems (system: (packagesFor system).nixfmt);
    };
}
