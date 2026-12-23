# shellcheck shell=bash
# SPDX-License-Identifier: Apache-2.0
# One run at a time in a shared folder, for rattle-prove and tools/rattle-mac/build.sh. selfbuild.py's Slot follows the same rule.
#
# take_lock LOCK [NAME] waits until it has LOCK, and says after 2 s what it waits for. give_lock LOCK gives it back.
#
# The lock is a flock on LOCK.owner, as in tools/rattle-store: macOS gives it back when this script, and everything that it
# started since, has ended, however it ended. So a compiler that outlives a killed script is waited for too, and of several
# that wait only one gets it. The folder LOCK is the lock of older versions, which wait for it. One with an owner's note is
# from this version, so whoever has the flock can take it over. One without may be in use, and is never taken.
# File descriptor 9 has the flock, so a script holds one of these at a time.
take_lock() {
  exec 9>> "$1.owner"
  perl -e '
    use strict; use warnings; use Fcntl ":flock"; use POSIX ();
    my ($lock, $pid, $name) = @ARGV;
    my ($start, $next) = (time, 2);
    sub owner { open(my $f, "<", "$lock/owner") or return ""; my $text = <$f> // ""; chomp $text; $text }
    sub pause {
      if (time - $start >= $next) { print STDERR "$name: waiting for $lock: $_[0]\n"; $next += 300 }
      select(undef, undef, undef, 0.2);
    }
    open(my $own, ">>&=", 9) or die "$name: no lock file for $lock: $!\n";
    until (flock($own, LOCK_EX | LOCK_NB)) {
      $!{EWOULDBLOCK} || $!{EINTR} or die "$name: cannot lock $lock.owner: $!\n";
      my $who = owner(); pause($who ? "$who has it" : "another run has it");
    }
    until (mkdir $lock) {
      $!{EEXIST} or die "$name: cannot create $lock: $!\n";
      if (my $who = owner()) { print STDERR "$name: $who left $lock behind, and has ended. This run takes it over\n"; last }
      pause("it does not say whose it is, so an older version may be using it. Remove the folder if none runs");
    }
    open(my $note, ">", "$lock/owner.new") or die "$name: cannot write in $lock: $!\n";
    print $note "$name, process $pid, since ", POSIX::strftime("%Y-%m-%d %H:%M:%S", localtime), "\n";
    close($note) && rename("$lock/owner.new", "$lock/owner") or die "$name: cannot write in $lock: $!\n";
  ' "$1" "$$" "${2:-$(basename "$0")}"
}

give_lock() {
  mv "$1" "$1.gone.$$" 2> /dev/null && rm -rf "$1.gone.$$"  # never there without its note
  exec 9>&-
}
