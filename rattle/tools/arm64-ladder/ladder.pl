#!/usr/bin/perl
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# The parts of run.sh that need JSON, timeouts or byte comparisons. Only core Perl (macOS has 5.34).
#
#   ladder.pl rungs CATALOG
#       prints each rung: id, milestone, count, title.
#   ladder.pl prepare CATALOG REPO WORK RUNGS MATCH LIMIT
#       makes WORK/NNNN-SLUG for each program of the rungs (comma-separated ids, "M1" for a milestone's, or
#       "all") whose id matches the Perl regex MATCH; at most LIMIT (0: all). Each folder gets `crates` (stage0's
#       CRATES list, with absolute roots), `staged/` (the files that a program copies beside its root) and
#       `program.json`. Prints a line for each: folder, order, rung, runnable (1/0), id, root, crate, proved, needs.
#   ladder.pl exec SECONDS LOG -- COMMAND...
#       runs COMMAND in its own process group, with stdout and stderr to LOG, and kills the group after
#       SECONDS. Exits with its status (128 + signal for a signal), or 124 if it timed out; then the last line
#       of LOG is "ladder.pl: timed out after SECONDS s", since COMMAND can exit 124 too (xargs does when a
#       child exits 255, as stage0's steps do when they fail).
#   ladder.pl run FOLDER BINARY SECONDS REPO
#       runs BINARY as tests/defs.bzl (or compiler/test-harness/compare.sh) would, then compares. Prints one
#       line: verdict (PASS, FAIL or TIMEOUT), status, expected status, stdout (same, differs, -), seconds, detail.

use strict;
use warnings;
use JSON::PP;
use POSIX qw(:sys_wait_h setpgid);
use File::Path qw(make_path);
use File::Copy qw(copy);
use File::Basename qw(dirname basename);
use Time::HiRes qw(time sleep);

sub slurp {
    my ($path) = @_;
    open(my $f, '<:raw', $path) or return undef;
    local $/;
    my $text = <$f>;
    close $f;
    return $text // '';
}

sub spew {
    my ($path, $text) = @_;
    open(my $f, '>:raw', $path) or die "can't write $path: $!\n";
    print $f $text;
    close $f;
}

sub load_catalog {
    my ($path) = @_;
    my $text = slurp($path) // die "can't read $path\n";
    return JSON::PP->new->utf8->decode($text);
}

# A shell's status for what waitpid gave.
sub shell_status {
    my ($raw) = @_;
    return 128 + WTERMSIG($raw) if WIFSIGNALED($raw);
    return WEXITSTATUS($raw);
}

# Starts COMMAND (a list) in a process group of its own. SETUP runs in the child first.
sub start {
    my ($setup, @command) = @_;
    my $pid = fork();
    die "fork: $!\n" unless defined $pid;
    if ($pid == 0) {
        setpgid(0, 0);
        $setup->() if $setup;
        exec { $command[0] } @command or do { print STDERR "can't run $command[0]: $!\n"; POSIX::_exit(127) };
    }
    setpgid($pid, $pid);    # also from here, so that a kill can't come before the child's own call
    return $pid;
}

sub kill_group {
    my ($pid) = @_;
    kill 'TERM', -$pid;
    for (1 .. 20) {
        return if waitpid($pid, WNOHANG) == $pid;
        sleep 0.05;
    }
    kill 'KILL', -$pid;
    waitpid($pid, 0);
}

# Waits for PID until DEADLINE (an absolute time). Gives (status, timed_out). POLL, if given, is called each
# tick with the pid, for the signal option.
sub wait_until {
    my ($pid, $deadline, $poll) = @_;
    while (1) {
        my $done = waitpid($pid, WNOHANG);
        if ($done == $pid) {
            my $raw = $?;
            kill 'KILL', -$pid;    # whatever it left behind in its group
            return (shell_status($raw), 0);
        }
        if (time() >= $deadline) {
            kill_group($pid);
            return (undef, 1);
        }
        $poll->($pid) if $poll;
        sleep 0.01;
    }
}

sub selected {
    my ($catalog, $rungs, $match, $limit) = @_;
    my %want;
    my @tokens = split /,/, $rungs;
    my @chosen;
    for my $program (@{ $catalog->{programs} }) {
        my $rung = $program->{rung};
        (my $milestone = $rung) =~ s/\..*//;
        my $ok = 0;
        for my $token (@tokens) {
            $ok = 1 if $token eq 'all' || lc($token) eq $rung || lc($token) eq $milestone;
        }
        next unless $ok;
        next if $match ne '' && $program->{id} !~ /$match/;
        push @chosen, $program;
        last if $limit && @chosen >= $limit;
    }
    return @chosen;
}

sub command_rungs {
    my ($path) = @_;
    my $catalog = load_catalog($path);
    for my $rung (@{ $catalog->{rungs} }) {
        printf "%-5s %-3s %5d  %s\n", $rung->{id}, $rung->{milestone}, $rung->{count}, $rung->{title};
    }
}

sub command_prepare {
    my ($path, $repo, $work, $rungs, $match, $limit) = @_;
    my $catalog = load_catalog($path);
    my $crates = $catalog->{crates};
    my $json = JSON::PP->new->utf8->canonical->pretty;
    for my $program (selected($catalog, $rungs, $match, $limit)) {
        (my $slug = $program->{id}) =~ s/[^A-Za-z0-9_.-]+/_/g;
        $slug = substr($slug, -60) if length $slug > 60;
        my $folder = sprintf "%s/%04d-%s", $work, $program->{order}, $slug;
        make_path("$folder/staged", "$folder/scratch");
        my @lines;
        for my $label (@{ $program->{crates} }) {
            my $crate = $crates->{$label} or die "$program->{id}: no crate $label in the catalog\n";
            push @lines, join(' ', $crate->{name}, "$repo/$crate->{root}", @{ $crate->{deps} });
        }
        my $app = $program->{app};
        my $root = $app->{root};
        $root = $root =~ s/^\@STAGED\@/$folder\/staged/r;
        $root = "$repo/$root" unless $root =~ m{^/};
        push @lines, join(' ', $app->{name}, $root, @{ $app->{deps} });
        spew("$folder/crates", join("\n", @lines) . "\n");
        for my $copy (@{ $program->{stage} || [] }) {
            my $to = "$folder/staged/$copy->{to}";
            make_path(dirname($to));
            my $text = slurp("$repo/$copy->{from}") // die "can't stage $copy->{from}: $!\n";
            # A .rs file is in the Rust dialect, and the attribute says so for a .rt one.
            $text = "#![dialect(Rust)]\n" . $text if ($copy->{dialect} // '') eq 'Rust' && $text !~ /^\s*#!\[dialect\(/m;
            spew($to, $text);
        }
        spew("$folder/program.json", $json->encode($program));
        print join("\t", $folder, $program->{order}, $program->{rung}, $program->{runnable} ? 1 : 0,
            $program->{id}, $root, $app->{name}, $program->{proved} ? 1 : 0, join(',', @{ $program->{needs} }) || '-'), "\n";
    }
}

sub command_exec {
    my ($seconds, $log, @command) = @_;
    shift @command if @command && $command[0] eq '--';
    my $pid = start(sub {
        open(STDIN, '<', '/dev/null');
        open(STDOUT, '>', $log) or POSIX::_exit(127);
        open(STDERR, '>&', \*STDOUT);
    }, @command);
    my ($status, $timed_out) = wait_until($pid, time() + $seconds);
    if ($timed_out) {
        open(my $f, '>>', $log) or die "can't write $log: $!\n";
        print $f "\nladder.pl: timed out after $seconds s\n";
        close $f;
        exit 124;
    }
    exit $status;
}

sub strip_spaces {
    my ($text) = @_;
    $text =~ s/\s+//g;
    return $text;
}

# Runs one executable. Gives (status or undef for a timeout, seconds).
sub run_one {
    my (%a) = @_;
    my @ulimits = @{ $a{ulimits} || [] };
    my @command = ($a{binary}, @{ $a{arguments} });
    if (@ulimits) {
        # As tests/defs.bzl: `ulimit -s 8192 || exit`, then the program.
        my $limits = join('', map { "ulimit $_ || exit 125; " } @ulimits);
        @command = ('/bin/sh', '-c', $limits . 'exec "$0" "$@"', @command);
    }
    my $begin = time();
    my $pid = start(sub {
        chdir $a{cwd} or POSIX::_exit(126);
        $ENV{$_} = $a{variables}{$_} for keys %{ $a{variables} || {} };
        open(STDIN, '<', $a{input} // '/dev/null') or POSIX::_exit(126);
        open(STDOUT, '>', $a{stdout}) or POSIX::_exit(126);
        open(STDERR, '>', $a{stderr}) or POSIX::_exit(126);
    }, @command);
    my $poll;
    if ($a{signal}) {
        # As tests/defs.bzl: once it has printed something, send it the signal.
        my $sent = 0;
        $poll = sub {
            my ($child) = @_;
            if (!$sent && -s $a{stdout}) {
                kill $a{signal}, $child;
                $sent = 1;
            }
        };
    }
    my ($status, $timed_out) = wait_until($pid, $begin + $a{seconds}, $poll);
    return ($timed_out ? undef : $status, time() - $begin);
}

sub command_run {
    my ($folder, $binary, $seconds, $repo) = @_;
    my $program = JSON::PP->new->utf8->decode(slurp("$folder/program.json"));
    my $expect = $program->{expect};
    my $scratch = "$folder/scratch";
    my @arguments = @{ $expect->{arguments} || [] };
    unshift @arguments, $scratch if $expect->{argument_is_scratch};
    my $cwd = $expect->{in_source} ? "$repo/$program->{package}" : $scratch;

    # compare.sh: with in_source, each executable it has to write starts as a copy of true.
    for my $run (@{ $expect->{runs} || [] }) {
        copy('/usr/bin/true', "$scratch/$run->{name}");
        chmod 0755, "$scratch/$run->{name}";
    }

    my ($status, $took) = run_one(
        binary => $binary, arguments => \@arguments, cwd => $cwd, seconds => $seconds,
        input => $expect->{input} ? "$repo/$expect->{input}" : undef,
        stdout => "$folder/stdout", stderr => "$folder/stderr",
        variables => $expect->{variables}, ulimits => $expect->{ulimits}, signal => $expect->{signal});
    my $wanted = $expect->{status} // 0;
    # A stack's guard page is PROT_NONE. Touching one is SIGSEGV on Linux and SIGBUS on macOS.
    $wanted = 138 if $^O eq 'darwin' && $wanted == 139 && defined $status && $status == 138;
    my $shown = sprintf "%.2f", $took;
    if (!defined $status) {
        print join("\t", 'TIMEOUT', 'killed', $wanted, '-', $shown, "no exit in ${seconds}s"), "\n";
        return;
    }

    my $printed = slurp("$folder/stdout") // '';
    my ($same, $detail);
    if (($expect->{compare} // '') eq 'no_whitespace') {
        # reference/tests/run.sh: what it prints, then "returns N", with no spaces, against the //= lines.
        $same = strip_spaces($printed . "returns $status") eq strip_spaces($expect->{text} // '');
        $wanted = $status if $same;    # the status is part of the text
    } else {
        my $want = $expect->{output} ? slurp("$repo/$expect->{output}") : '';
        if (!defined $want) {
            print join("\t", 'FAIL', $status, $wanted, '-', $shown, "can't read $expect->{output}"), "\n";
            return;
        }
        $same = $printed eq $want;
        if (!$same) {
            my $expected_file = $expect->{output} ? "$repo/$expect->{output}" : '/dev/null';
            system("diff -u '$expected_file' '$folder/stdout' > '$folder/stdout.diff' 2>&1");
            my $at = 0;
            $at++ while $at < length($printed) && $at < length($want) && substr($printed, $at, 1) eq substr($want, $at, 1);
            $detail = sprintf "stdout: %d bytes, wanted %d, first difference at byte %d", length($printed), length($want), $at;
        }
    }
    my @problems;
    push @problems, "status $status, wanted $wanted" if $status != $wanted;
    push @problems, "the shell refused: ulimit " . join(', ', @{ $expect->{ulimits} })
        if $status == 125 && @{ $expect->{ulimits} || [] };
    push @problems, $detail // 'stdout differs' unless $same;
    if (@problems) {
        my ($first) = grep { /\S/ } split /\n/, (slurp("$folder/stderr") // '');
        push @problems, 'stderr: ' . substr($first, 0, 80) if defined $first;
    }

    # compare.sh's runs: each written executable has to print its NAME.stdout and end with NAME.status.
    if (!@problems && @{ $expect->{runs} || [] }) {
        my $true = slurp('/usr/bin/true');
        for my $run (@{ $expect->{runs} }) {
            my $written = "$scratch/$run->{name}";
            if ((slurp($written) // '') eq $true) {
                push @problems, "nothing wrote runs/$run->{name}";
                last;
            }
            my ($ran, undef) = run_one(
                binary => $written, arguments => [], cwd => $scratch, seconds => $seconds,
                input => $run->{stdin} ? "$repo/$run->{stdin}" : undef,
                stdout => "$written.printed", stderr => "$written.stderr", variables => {}, ulimits => []);
            if (!defined $ran) {
                push @problems, "runs/$run->{name} timed out";
                last;
            }
            if ((slurp("$written.printed") // '') ne (slurp("$repo/$run->{stdout}") // '')) {
                push @problems, "runs/$run->{name} printed something else";
                last;
            }
            if ($ran != $run->{status}) {
                push @problems, "runs/$run->{name} ended with $ran, wanted $run->{status}";
                last;
            }
        }
    }
    print join("\t", @problems ? 'FAIL' : 'PASS', $status, $wanted, $same ? 'same' : 'differs', $shown,
        @problems ? join('; ', @problems) =~ s/[\t\r\n]+/ /gr : '-'), "\n";
}

my $command = shift @ARGV // '';
if ($command eq 'rungs') { command_rungs(@ARGV) }
elsif ($command eq 'prepare') { command_prepare(@ARGV) }
elsif ($command eq 'exec') { command_exec(@ARGV) }
elsif ($command eq 'run') { command_run(@ARGV) }
else { die "usage: ladder.pl rungs|prepare|exec|run ...\n" }
