$(function(){
    var networks = undefined;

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

    $.get("/regcode", function(data){
        if(data.length !== 0){
            $('#regcode').val(data);
        } else { 
            $('.reg-row').hide(); // no reg code, so hide that part of the UI
	}
    });

    $.get("/networks", function(data){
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

    $.get("/hostname", function(data){
        if(data && data.length){
            $('#ssh-example').text('ssh pi@' + data.trim() + '.local');
        }
    });

    $('#connect-form').submit(function(ev){
        ev.preventDefault();
        var ssid = $('#ssid-select option:selected').text() || 'the network you selected';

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
