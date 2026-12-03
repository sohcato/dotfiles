# .bashrc

# Source global definitions
if [ -f /etc/bashrc ]; then
    . /etc/bashrc
fi

# User specific environment
if ! [[ "$PATH" =~ "$HOME/.local/bin:$HOME/bin:" ]]; then
    PATH="$HOME/.local/bin:$HOME/bin:$PATH"
fi
export PATH

# Uncomment the following line if you don't like systemctl's auto-paging feature:
export SYSTEMD_PAGER=

# User specific aliases and functions
if [ -d ~/.bashrc.d ]; then
    for rc in ~/.bashrc.d/*; do
        if [ -f "$rc" ]; then
            . "$rc"
        fi
    done
fi
unset rc

##### TOOLS #####
# Add user binaries to PATH
export PATH="${PATH}:${HOME}/.local/bin/"

# Add cargo binary path to PATH
export PATH="${HOME}/.cargo/bin:${PATH}"

export NVM_DIR="$HOME/.config/nvm" 
[ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh"  # This loads nvm
[ -s "$NVM_DIR/bash_completion" ] && \. "$NVM_DIR/bash_completion"  # This loads nvm bash_completion

##### APPLICATION PATHS/VARIABLES #####
# VSCode
export PATH="/home/sohcato/.local/bin/VSCode-linux-arm64:$PATH"

# Element
export PATH="/home/sohcato/.local/bin/element-desktop:$PATH"

# Export TTY variable so that pinetry knows which terminal window to hijack to display its prompt
export GPG_TTY=$(tty)

# Sway
export XDG_CURRENT_DESKTOP=sway
export XDG_SESSION_DESKTOP=sway

# Base directory for config files
export XDG_CONFIG_HOME=/home/sohcato/.config

# Use Mesa's CPU software renderer llvmpipe
export MESA_LOADER_DRIVER_OVERRIDE=llvmpipe

##### CUSTOM PREFERENCES / QUALITY OF LIFE #####

# Contextual completion
if [[ $- == *i* ]]
then
    bind '"\e[A": history-search-backward'
    bind '"\e[B": history-search-forward'
fi

# Auto-start and reuse a single ssh-agent across terminals
SSH_ENV="$HOME/.ssh/agent.env"

# Start ssh-agent if not running
start_agent() {
    (umask 077; ssh-agent > "${SSH_ENV}")
    . "${SSH_ENV}" > /dev/null
}

if [ -f "${SSH_ENV}" ]; then
    . "${SSH_ENV}" > /dev/null
    # Check if the recorded PID is still a running ssh-agent process
    ps -ef | grep "${SSH_AGENT_PID}" | grep ssh-agent$ > /dev/null || {
        start_agent
    }
else
    start_agent
fi

# Add key if not already loaded
ssh-add -l | grep -q "$(ssh-keygen -lf ~/.ssh/id_ed25519 | awk '{print $2}')" || ssh-add ~/.ssh/id_ed25519

# Set default editors to vim instead of nano
export EDITOR=vim
export VISUAL=vim

# Append history instantly across all tmux panes and sessions
export HISTCONTROL=ignoreboth:erasedups
shopt -s histappend
export PROMPT_COMMAND="history -a; history -c; history -r; $PROMPT_COMMAND"

# Aliases
alias ssh='TERM=xterm-256color ssh'
alias vim="nvim"
alias reload="swaymsg reload"
alias obsidian="flatpak run md.obsidian.Obsidian"
alias blue="bluetui"
alias fetch="fastfetch"
