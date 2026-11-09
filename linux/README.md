# setup

## linux bash aliases
```bash
cp linux/.bash_aliases linux/.dotenv linux/.gitconfig linux/.cloclo ~
pushd ~ && . .bash_aliases && popd
```

## tmux conf
```bash
sudo apt update -y && sudo apt install -y tmux acpi graphviz cmatrix ffmpeg btop jq tcpdump
cp -R linux/.tmux/ ~
ln -s ~/.tmux/tmux.conf.symlink ~/.tmux.conf
```

## btop conf
```bash
mkdir -p ~/.config && cp -r linux/.config/btop ~/.config
```

### alacritty
#### install
[Reference](https://snapcraft.io/install/alacritty/ubuntu)
```bash
sudo snap install alacritty --classic
```

#### conf
```bash
mkdir -p ~/.config && cp -R linux/.config/alacritty
```

### gpu
#### amdgpu
to display amdgpu stats, install the required package:
```bash
sudo apt install rocm-smi
```