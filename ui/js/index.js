$(function(){
    var networks = undefined;
    var scanRequest = 0; // used to ignore out of date /networks replies
    var statusTimer = null;

    function showHideFormFields() {
        var security = $(this).find(':selected').attr('data-security');
        // start off with all fields hidden
        $('#identity-group').addClass('hidden');
        $('#passphrase-group').addClass('hidden');
        $('#hidden-ssid-group').addClass('hidden');

        if(security === 'NONE') {
            return; // nothing to do
        }
        if(security === 'ENTERPRISE') {
            $('#identity-group').removeClass('hidden');
            $('#passphrase-group').removeClass('hidden');
            return;
        } 
        if(security === 'HIDDEN') {
            $('#hidden-ssid-group').removeClass('hidden');
            // fall through
        } 
        // otherwise security is HIDDEN, WEP, WPA, or WPA2 which need password
        $('#passphrase-group').removeClass('hidden');
    }

    $('#ssid-select').change(showHideFormFields);

    // True when the chosen client adapter is a different one from the adapter
    // running this hotspot (the hotspot then stays up while connecting).
    function usingSeparateAdapter() {
        if($('#iface-group').hasClass('hidden')) {
            return false; // single adapter
        }
        return $('#iface-select option:selected').attr('data-ap') !== '1';
    }

    function updateIfaceHelp() {
        if($('#iface-select option:selected').attr('data-ap') === '1') {
            $('#iface-help').text('This adapter is running the hotspot. This page will disconnect while it switches networks.');
        } else {
            $('#iface-help').text('This page stays connected while this adapter joins the network.');
        }
    }

    // Fill the network list for the given adapter MAC ('' = default adapter).
    function loadNetworks(mac) {
        var thisRequest = ++scanRequest;
        $('#ssid-select').empty().append($('<option>').text('Scanning...'));
        $('#hidden-ssid-group, #identity-group, #passphrase-group').addClass('hidden');

        $.get("/networks", {iface: mac}, function(data){
            if(thisRequest !== scanRequest) {
                return; // a newer request replaced this one
            }
            $('#ssid-select').empty();
            if(data.length === 0){
                $('.before-submit').hide();
                $('#no-networks-message').removeClass('hidden');
            } else {
                networks = JSON.parse(data);
                $.each(networks, function(i, val){
                    $('#ssid-select').append(
                        $('<option>')
                            .text(val.ssid)
                            .attr('val', val.ssid)
                            .attr('data-security', val.security.toUpperCase())
                    );
                });

                jQuery.proxy(showHideFormFields, $('#ssid-select'))();
            }
        });
    }

    $.get("/interfaces", function(data){
        var info = {devices: [], 'default': ''};
        try { info = JSON.parse(data); } catch(e) {}

        // Only offer a choice when there is more than one Wi-Fi adapter.
        if(info.devices.length > 1) {
            $.each(info.devices, function(i, d){
                var label = d.iface + ' (' + d.mac + (d.driver ? ', ' + d.driver : '') + ')';
                if(d.is_ap) {
                    label += ' - hotspot';
                }
                $('#iface-select').append(
                    $('<option>')
                        .text(label)
                        .attr('value', d.mac)
                        .attr('data-ap', d.is_ap ? '1' : '0')
                );
            });
            $('#iface-select').val(info['default']);
            $('#iface-group').removeClass('hidden');
            updateIfaceHelp();
            loadNetworks($('#iface-select').val());
        } else {
            loadNetworks('');
        }
    });

    $('#iface-select').change(function(){
        updateIfaceHelp();
        loadNetworks($(this).val());
    });

    $.get("/regcode", function(data){
        if(data.length !== 0){
            $('#regcode').val(data);
        } else { 
            $('.reg-row').hide(); // no reg code, so hide that part of the UI
	}
    });

    $.get("/hostname", function(data){
        if(data && data.length){
            $('#ssh-example').text('ssh pi@' + data.trim() + '.local');
            $('#adapter-ssh').text('ssh pi@' + data.trim() + '.local');
        }
    });

    // Connecting on a separate adapter: the hotspot stays up, so poll the
    // device for the result.
    function showAdapterState(which) {
        $('#adapter-connecting, #adapter-connected, #adapter-failed').addClass('hidden');
        $('#adapter-' + which).removeClass('hidden');
    }

    function pollStatus() {
        $.ajax({url: '/status', cache: false, dataType: 'text'}).done(function(data){
            var st = {};
            try { st = JSON.parse(data); } catch(e) { return; }
            if(st.state === 'connected') {
                clearInterval(statusTimer);
                $('#adapter-ip').text(st.ip || 'unknown');
                showAdapterState('connected');
            } else if(st.state === 'failed') {
                clearInterval(statusTimer);
                showAdapterState('failed');
            }
        });
    }

    $('#close-hotspot').click(function(){
        $(this).prop('disabled', true);
        $.get('/skip');
    });

    $('#try-again').click(function(){
        $('#adapter-status').addClass('hidden');
        $('.before-submit').show();
        loadNetworks($('#iface-select').val() || '');
    });

    function connectOnSeparateAdapter(ssid) {
        $('.before-submit').hide();
        $('.reg-row').hide();
        $('.adapter-ssid').text(ssid);
        showAdapterState('connecting');
        $('#adapter-status').removeClass('hidden');

        $.post('/connect', $('#connect-form').serialize());

        // Give the device a moment to mark the attempt as started so we
        // do not read the result of a previous attempt.
        clearInterval(statusTimer);
        setTimeout(function(){
            statusTimer = setInterval(pollStatus, 2000);
        }, 1500);
    }

    $('#connect-form').submit(function(ev){
        ev.preventDefault();
        var ssid = $('#ssid-select option:selected').text() || 'the network you selected';

        if(usingSeparateAdapter()) {
            connectOnSeparateAdapter(ssid);
            return;
        }

        // Show next steps immediately. The hotspot drops as soon as we
        // try to join the selected network, so we cannot wait for the reply.
        $('.before-submit').hide();
        $('.reg-row').hide();
        $('#chosen-ssid').text(ssid);
        $('#chosen-ssid-2').text(ssid);
        $('#next-steps').removeClass('hidden');

        // 20 second countdown while the hotspot is still up
        var seconds = 20;
        var timer = setInterval(function(){
            seconds -= 1;
            if(seconds < 0){
                clearInterval(timer);
                $('#countdown').text('0');
                $('#countdown-bar').css('width', '0%').text('switching...');
                $('#switch-now').prop('disabled', true);
                return;
            }
            $('#countdown').text(seconds);
            $('#countdown-bar').css('width', (seconds / 20 * 100) + '%').text(seconds + 's');
        }, 1000);

        $('#switch-now').off('click').on('click', function(){
            clearInterval(timer);
            $('#countdown').text('0');
            $('#countdown-bar').css('width', '0%').text('switching...');
            $(this).prop('disabled', true);
            $.get('/skip');
        });

        $.post('/connect', $('#connect-form').serialize());
    });
});
